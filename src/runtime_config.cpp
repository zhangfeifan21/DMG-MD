#include "dmgmd/runtime_config.hpp"

#include <algorithm>
#include <cstdlib>
#include <stdexcept>
#include <string>
#include <utility>

#include "dmgmd/mpi_runtime.hpp"

namespace dmgmd {
namespace {

bool parse_binary_flag(const std::optional<std::string>& value, const char* name, bool allow_empty)
{
  if (!value.has_value()) return false;
  if (allow_empty && value->empty()) return false;
  if (*value == "0") return false;
  if (*value == "1") return true;
  throw std::invalid_argument(std::string(name) + " must be 0 or 1");
}

DomainNptMode parse_domain_npt_mode(const std::optional<std::string>& value)
{
  if (!value.has_value()) return DomainNptMode::affine;
  if (*value == "off") return DomainNptMode::off;
  if (*value == "rebuild") return DomainNptMode::rebuild;
  if (*value == "affine") return DomainNptMode::affine;
  throw std::invalid_argument("DMGMD_DOMAIN_NPT must be off, rebuild, or affine");
}

gpumd_compat::DomainPartitionMode parse_partition_mode(const std::optional<std::string>& value)
{
  const std::string mode = value.value_or("off");
  if (mode == "off") return gpumd_compat::DomainPartitionMode::off;
  if (mode == "serial") return gpumd_compat::DomainPartitionMode::serial;
  if (mode == "verify") return gpumd_compat::DomainPartitionMode::verify;
  throw std::invalid_argument("DMGMD_DOMAIN_PARTITION must be off, serial or verify");
}

gpumd_compat::DomainOverlapMode parse_overlap_mode(const std::optional<std::string>& value)
{
  const std::string mode = value.value_or("off");
  if (mode == "off") return gpumd_compat::DomainOverlapMode::off;
  if (mode == "wait") return gpumd_compat::DomainOverlapMode::wait;
  if (mode == "poll") return gpumd_compat::DomainOverlapMode::poll;
  throw std::invalid_argument("DMGMD_DOMAIN_OVERLAP must be off, wait or poll");
}

gpumd_compat::DomainSchedule parse_schedule(const std::optional<std::string>& value)
{
  const std::string mode = value.value_or("split");
  if (mode == "split") return gpumd_compat::DomainSchedule::split;
  if (mode == "producer") return gpumd_compat::DomainSchedule::producer;
  if (mode == "producer-compact") return gpumd_compat::DomainSchedule::producer_compact;
  if (mode == "producer-geometry") return gpumd_compat::DomainSchedule::producer_geometry;
  throw std::invalid_argument(
      "DMGMD_DOMAIN_SCHEDULE must be split or producer or producer-compact or producer-geometry");
}

std::string raw_spelling(const std::optional<std::string>& value)
{
  return value.has_value() ? ("set:" + *value) : "unset";
}

}  // namespace

std::optional<std::string> process_env_lookup(const char* name)
{
  const char* value = std::getenv(name);
  if (value == nullptr) return std::nullopt;
  return std::string(value);
}

RuntimeConfig parse_runtime_config(const EnvLookup& lookup, const RunProgram& program)
{
  const bool npt = program_uses_npt(program);
  const bool stateful = std::any_of(program.commands.begin(), program.commands.end(),
      [](const Command& command) {
        const auto* ensemble = std::get_if<EnsembleCommand>(&command.data);
        return ensemble && (ensemble->kind == EnsembleKind::nvt_nhc ||
                            ensemble->kind == EnsembleKind::nvt_bdp ||
                            ensemble->kind == EnsembleKind::npt_scr);
      });
  const bool stochastic = std::any_of(program.commands.begin(), program.commands.end(),
      [](const Command& command) {
        const auto* ensemble = std::get_if<EnsembleCommand>(&command.data);
        return ensemble && (ensemble->kind == EnsembleKind::nvt_bdp ||
                            ensemble->kind == EnsembleKind::npt_scr);
      });

  // Preserve ensemble environment guards (NPT & new NVT ensembles reject non-default
  // experimental partition/overlap/schedule/trace settings before any scientific output).
  if (stateful || npt) {
    for (const auto& option : std::array<std::pair<const char*, const char*>, 4>{{
             {"DMGMD_DOMAIN_PARTITION", "off"},
             {"DMGMD_DOMAIN_OVERLAP", "off"},
             {"DMGMD_DOMAIN_SCHEDULE", "split"},
             {"DMGMD_OVERLAP_TRACE", "0"}}}) {
      const auto value = lookup(option.first);
      if (value.has_value() && *value != option.second) {
        if (npt) {
          throw std::runtime_error(std::string("NPT requires ") + option.first + "=" +
                                   option.second + " (got '" + *value + "')");
        }
        throw std::runtime_error(std::string("new NVT ensembles require ") +
                                 option.first + "=" + option.second);
      }
    }
  }

  RuntimeConfig cfg;
  cfg.domain_npt = parse_domain_npt_mode(lookup("DMGMD_DOMAIN_NPT"));
  cfg.partition_mode = parse_partition_mode(lookup("DMGMD_DOMAIN_PARTITION"));
  cfg.schedule = parse_schedule(lookup("DMGMD_DOMAIN_SCHEDULE"));
  cfg.overlap_mode = parse_overlap_mode(lookup("DMGMD_DOMAIN_OVERLAP"));

  if (cfg.overlap_mode != gpumd_compat::DomainOverlapMode::off &&
      cfg.partition_mode == gpumd_compat::DomainPartitionMode::off) {
    throw std::invalid_argument(
        "DMGMD_DOMAIN_OVERLAP requires DMGMD_DOMAIN_PARTITION=serial or verify");
  }

  cfg.overlap_trace = parse_binary_flag(lookup("DMGMD_OVERLAP_TRACE"), "DMGMD_OVERLAP_TRACE", false);
  if (cfg.overlap_trace && cfg.overlap_mode == gpumd_compat::DomainOverlapMode::off) {
    throw std::invalid_argument("DMGMD_OVERLAP_TRACE requires overlap mode");
  }

  const auto force_replicated = lookup("DMGMD_FORCE_REPLICATED_FULL");
  cfg.force_replicated_for_testing = force_replicated.has_value() && *force_replicated == "1";

  cfg.domain_diagnostics =
      parse_binary_flag(lookup("DMGMD_DOMAIN_DIAGNOSTICS"), "DMGMD_DOMAIN_DIAGNOSTICS", true);
  cfg.domain_timing =
      parse_binary_flag(lookup("DMGMD_DOMAIN_TIMING"), "DMGMD_DOMAIN_TIMING", true);
  cfg.domain_trace =
      parse_binary_flag(lookup("DMGMD_DOMAIN_TRACE"), "DMGMD_DOMAIN_TRACE", true);
  if (cfg.domain_trace && !cfg.domain_timing) {
    throw std::runtime_error("DMGMD_DOMAIN_TRACE=1 requires DMGMD_DOMAIN_TIMING=1");
  }

  if (stochastic) {
    const auto seed = lookup("DMGMD_ENSEMBLE_SEED");
    cfg.ensemble_seed = parse_ensemble_seed(seed.has_value() ? seed->c_str() : nullptr);
  } else {
    cfg.ensemble_seed = kDefaultEnsembleSeed;
  }

  return cfg;
}

RuntimeConfig load_runtime_config(MpiRuntime& mpi, const RunProgram& program)
{
  // Pack raw spellings of all 10 managed variables into a single broadcast comparison
  // so every rank agrees on exact presence and spelling before parsing.
  std::string local_bundle;
  for (const char* name : kRuntimeConfigEnvVars) {
    const std::string spelling = raw_spelling(process_env_lookup(name));
    local_bundle += std::to_string(spelling.size());
    local_bundle.push_back(':');
    local_bundle += spelling;
    local_bundle.push_back('\n');
  }
  const std::string root_bundle = mpi.broadcast_string(mpi.is_root() ? local_bundle : "");
  if (!mpi.allreduce_all_passed(local_bundle == root_bundle, "runtime configuration consistency")) {
    // Identify the first mismatched variable with a specific diagnostic matching legacy expectations.
    static constexpr std::array<std::pair<const char*, const char*>, 10> kMismatchLabels = {{
        {"DMGMD_DOMAIN_NPT", "domain NPT mode"},
        {"DMGMD_DOMAIN_PARTITION", "domain partition mode"},
        {"DMGMD_DOMAIN_OVERLAP", "domain overlap mode"},
        {"DMGMD_DOMAIN_SCHEDULE", "domain force schedule"},
        {"DMGMD_OVERLAP_TRACE", "overlap trace mode"},
        {"DMGMD_FORCE_REPLICATED_FULL", "DMGMD_FORCE_REPLICATED_FULL enabled"},
        {"DMGMD_ENSEMBLE_SEED", "ensemble seed"},
        {"DMGMD_DOMAIN_TIMING", "domain timing configuration"},
        {"DMGMD_DOMAIN_TRACE", "domain trace configuration"},
        {"DMGMD_DOMAIN_DIAGNOSTICS", "domain diagnostics configuration"},
    }};
    for (const auto& [name, label] : kMismatchLabels) {
      const std::string local = raw_spelling(process_env_lookup(name));
      const std::string root = mpi.broadcast_string(mpi.is_root() ? local : "");
      if (!mpi.allreduce_all_passed(local == root, label)) {
        throw std::runtime_error(std::string(name) + " differs between MPI ranks (" + label + ")");
      }
    }
    throw std::runtime_error("runtime configuration differs between MPI ranks");
  }
  return parse_runtime_config(process_env_lookup, program);
}

}  // namespace dmgmd
