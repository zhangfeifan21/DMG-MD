#pragma once

#include <array>
#include <cstdint>
#include <functional>
#include <optional>
#include <string>

#include "dmgmd/ensemble_control.hpp"
#include "dmgmd/run_ir.hpp"
#include "gpumd_compat/domain_partition.hpp"

namespace dmgmd {

class MpiRuntime;

enum class DomainNptMode { off, rebuild, affine };

// Immutable simulation-policy and telemetry configuration parsed once at startup.
// MPI stack/transport variables (OMPI_*, UCX_HOME, DMGMD_COMM_*, DMGMD_CUDA_AWARE_PROBE)
// remain owned by MpiRuntime; per-rank fault injection (DMGMD_RANK_IO_FAULT) is exempt.
struct RuntimeConfig {
  DomainNptMode domain_npt = DomainNptMode::off;
  gpumd_compat::DomainPartitionMode partition_mode = gpumd_compat::DomainPartitionMode::off;
  gpumd_compat::DomainOverlapMode overlap_mode = gpumd_compat::DomainOverlapMode::off;
  gpumd_compat::DomainSchedule schedule = gpumd_compat::DomainSchedule::split;
  bool overlap_trace = false;
  bool force_replicated_for_testing = false;
  bool domain_timing = false;
  bool domain_trace = false;
  bool domain_diagnostics = false;
  std::uint64_t ensemble_seed = kDefaultEnsembleSeed;
};

using EnvLookup = std::function<std::optional<std::string>(const char* name)>;

// All 10 managed environment variable names in canonical order.
inline constexpr std::array<const char*, 10> kRuntimeConfigEnvVars = {
    "DMGMD_DOMAIN_NPT",
    "DMGMD_DOMAIN_PARTITION",
    "DMGMD_DOMAIN_OVERLAP",
    "DMGMD_DOMAIN_SCHEDULE",
    "DMGMD_OVERLAP_TRACE",
    "DMGMD_FORCE_REPLICATED_FULL",
    "DMGMD_ENSEMBLE_SEED",
    "DMGMD_DOMAIN_TIMING",
    "DMGMD_DOMAIN_TRACE",
    "DMGMD_DOMAIN_DIAGNOSTICS",
};

// Pure parser and cross-option validator (testable without MPI or setenv).
RuntimeConfig parse_runtime_config(const EnvLookup& lookup, const RunProgram& program);

// Default production EnvLookup adapter backed by std::getenv.
std::optional<std::string> process_env_lookup(const char* name);

// Production entry point: verifies raw-spelling equality across all MPI ranks
// for all 10 managed variables, then parses and validates against program.
RuntimeConfig load_runtime_config(MpiRuntime& mpi, const RunProgram& program);

}  // namespace dmgmd
