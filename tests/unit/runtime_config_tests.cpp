#include "dmgmd/runtime_config.hpp"

#include <iostream>
#include <stdexcept>
#include <string>
#include <unordered_map>

namespace {

dmgmd::EnvLookup from_map(std::unordered_map<std::string, std::string> values)
{
  return [values = std::move(values)](const char* name) -> std::optional<std::string> {
    const auto it = values.find(name);
    if (it == values.end()) return std::nullopt;
    return it->second;
  };
}

dmgmd::RunProgram make_program(dmgmd::EnsembleKind kind)
{
  const dmgmd::SourceLocation loc{"config_test.run", 1, "ensemble"};
  const dmgmd::SourceLocation run_loc{"config_test.run", 2, "run 1"};
  dmgmd::EnsembleCommand cmd{};
  cmd.kind = kind;
  cmd.initial_temperature = 300.0;
  cmd.final_temperature = 300.0;
  cmd.temperature_coupling = 100.0;
  return dmgmd::RunProgram{{{loc, cmd}, {run_loc, dmgmd::RunCommand{1}}}};
}

template <typename Fn>
void expect_throws(Fn&& fn, const std::string& expected_substring, const char* label)
{
  try {
    fn();
  } catch (const std::exception& error) {
    if (std::string(error.what()).find(expected_substring) == std::string::npos) {
      throw std::runtime_error(
          std::string(label) + ": unexpected error [" + error.what() +
          "], expected substring [" + expected_substring + "]");
    }
    return;
  }
  throw std::runtime_error(std::string(label) + ": expected exception was not thrown");
}

}  // namespace

int main()
{
  const auto nve = make_program(dmgmd::EnsembleKind::nve);
  const auto nvt_nhc = make_program(dmgmd::EnsembleKind::nvt_nhc);
  const auto nvt_bdp = make_program(dmgmd::EnsembleKind::nvt_bdp);
  const auto npt_scr = make_program(dmgmd::EnsembleKind::npt_scr);

  // 1. Defaults when environment is empty
  {
    const auto cfg = dmgmd::parse_runtime_config(from_map({}), nve);
    if (cfg.domain_npt != dmgmd::DomainNptMode::affine ||
        cfg.partition_mode != gpumd_compat::DomainPartitionMode::off ||
        cfg.overlap_mode != gpumd_compat::DomainOverlapMode::off ||
        cfg.schedule != gpumd_compat::DomainSchedule::split ||
        cfg.overlap_trace || cfg.force_replicated_for_testing ||
        cfg.domain_timing || cfg.domain_trace || cfg.domain_diagnostics ||
        cfg.ensemble_seed != dmgmd::kDefaultEnsembleSeed) {
      throw std::runtime_error("empty environment did not produce expected defaults");
    }
  }

  // 2. Valid rich NVE configuration
  {
    const auto cfg = dmgmd::parse_runtime_config(
        from_map({
            {"DMGMD_DOMAIN_NPT", "affine"},
            {"DMGMD_DOMAIN_PARTITION", "serial"},
            {"DMGMD_DOMAIN_OVERLAP", "poll"},
            {"DMGMD_DOMAIN_SCHEDULE", "producer-geometry"},
            {"DMGMD_OVERLAP_TRACE", "1"},
            {"DMGMD_FORCE_REPLICATED_FULL", "1"},
            {"DMGMD_DOMAIN_TIMING", "1"},
            {"DMGMD_DOMAIN_TRACE", "1"},
            {"DMGMD_DOMAIN_DIAGNOSTICS", "1"},
        }),
        nve);
    if (cfg.domain_npt != dmgmd::DomainNptMode::affine ||
        cfg.partition_mode != gpumd_compat::DomainPartitionMode::serial ||
        cfg.overlap_mode != gpumd_compat::DomainOverlapMode::poll ||
        cfg.schedule != gpumd_compat::DomainSchedule::producer_geometry ||
        !cfg.overlap_trace || !cfg.force_replicated_for_testing ||
        !cfg.domain_timing || !cfg.domain_trace || !cfg.domain_diagnostics) {
      throw std::runtime_error("valid rich NVE configuration parsed incorrectly");
    }
  }

  // 3. Stochastic ensemble seed parsing
  {
    const auto cfg = dmgmd::parse_runtime_config(
        from_map({{"DMGMD_ENSEMBLE_SEED", "42"}}), nvt_bdp);
    if (cfg.ensemble_seed != 42ULL) {
      throw std::runtime_error("DMGMD_ENSEMBLE_SEED=42 not applied for nvt_bdp");
    }
    const auto npt_cfg = dmgmd::parse_runtime_config(
        from_map({{"DMGMD_DOMAIN_NPT", "rebuild"}, {"DMGMD_ENSEMBLE_SEED", "99"}}),
        npt_scr);
    if (npt_cfg.domain_npt != dmgmd::DomainNptMode::rebuild || npt_cfg.ensemble_seed != 99ULL) {
      throw std::runtime_error("NPT SCR config parsed incorrectly");
    }
  }

  // 4. Invalid individual values
  expect_throws([&] { dmgmd::parse_runtime_config(from_map({{"DMGMD_DOMAIN_NPT", "bad"}}), nve); },
                "DMGMD_DOMAIN_NPT must be off, rebuild, or affine", "invalid domain_npt");
  expect_throws([&] { dmgmd::parse_runtime_config(from_map({{"DMGMD_DOMAIN_PARTITION", "bad"}}), nve); },
                "DMGMD_DOMAIN_PARTITION must be off, serial or verify", "invalid partition");
  expect_throws([&] { dmgmd::parse_runtime_config(from_map({{"DMGMD_DOMAIN_OVERLAP", "bad"}}), nve); },
                "DMGMD_DOMAIN_OVERLAP must be off, wait or poll", "invalid overlap");
  expect_throws([&] { dmgmd::parse_runtime_config(from_map({{"DMGMD_DOMAIN_SCHEDULE", "bad"}}), nve); },
                "DMGMD_DOMAIN_SCHEDULE must be split", "invalid schedule");
  expect_throws([&] { dmgmd::parse_runtime_config(from_map({{"DMGMD_OVERLAP_TRACE", "2"}}), nve); },
                "DMGMD_OVERLAP_TRACE must be 0 or 1", "invalid overlap_trace");
  expect_throws([&] { dmgmd::parse_runtime_config(from_map({{"DMGMD_DOMAIN_TIMING", "yes"}}), nve); },
                "DMGMD_DOMAIN_TIMING must be 0 or 1", "invalid timing");
  expect_throws([&] { dmgmd::parse_runtime_config(from_map({{"DMGMD_DOMAIN_TRACE", "yes"}}), nve); },
                "DMGMD_DOMAIN_TRACE must be 0 or 1", "invalid trace");
  expect_throws([&] { dmgmd::parse_runtime_config(from_map({{"DMGMD_DOMAIN_DIAGNOSTICS", "yes"}}), nve); },
                "DMGMD_DOMAIN_DIAGNOSTICS must be 0 or 1", "invalid diagnostics");

  // 5. Cross-option constraints
  expect_throws([&] { dmgmd::parse_runtime_config(from_map({{"DMGMD_DOMAIN_OVERLAP", "wait"}}), nve); },
                "DMGMD_DOMAIN_OVERLAP requires DMGMD_DOMAIN_PARTITION", "overlap without partition");
  expect_throws([&] { dmgmd::parse_runtime_config(from_map({{"DMGMD_OVERLAP_TRACE", "1"}}), nve); },
                "DMGMD_OVERLAP_TRACE requires overlap mode", "overlap_trace without overlap");
  expect_throws([&] { dmgmd::parse_runtime_config(from_map({{"DMGMD_DOMAIN_TRACE", "1"}}), nve); },
                "DMGMD_DOMAIN_TRACE=1 requires DMGMD_DOMAIN_TIMING=1", "trace without timing");

  // 6. Ensemble-specific exclusions (NPT and stateful NVT)
  expect_throws([&] { dmgmd::parse_runtime_config(from_map({{"DMGMD_DOMAIN_PARTITION", "serial"}}), npt_scr); },
                "NPT requires DMGMD_DOMAIN_PARTITION=off", "npt rejects partition");
  expect_throws([&] { dmgmd::parse_runtime_config(from_map({{"DMGMD_DOMAIN_SCHEDULE", "producer"}}), nvt_nhc); },
                "new NVT ensembles require DMGMD_DOMAIN_SCHEDULE=split", "nvt_nhc rejects schedule");
  expect_throws([&] { dmgmd::parse_runtime_config(from_map({{"DMGMD_ENSEMBLE_SEED", "not-a-number"}}), nvt_bdp); },
                "DMGMD_ENSEMBLE_SEED", "invalid stochastic seed");

  std::cout << "PASS: RuntimeConfig pure-CPU parser and validator tests\n";
  return 0;
}
