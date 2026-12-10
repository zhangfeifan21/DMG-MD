#pragma once

#include <array>
#include <chrono>
#include <cstdint>
#include <ctime>
#include <limits>
#include <stdexcept>

#include <cuda_runtime.h>

#include "dmgmd/mpi_runtime.hpp"

namespace dmgmd {
namespace detail {

enum class TimedStepClass : int { ordinary = 0, rebuild = 1 };

enum TimingField : int {
  kCount, kStepWall, kDecision, kMigration, kMembershipLayout,
  kAllocationUpload, kHaloPackDevice, kHaloTransferWait, kHaloUnpackDevice,
  kCellNeighborDevice, kNepDevice, kIntegrationDevice, kThermoDevice,
  kIntegrationHost, kThermoHost,
  kScientificOutputHost, kMpiWait, kRemainingHost, kTimingFieldCount
};

struct SegmentTiming {
  static constexpr int kHistogramBuckets = 12;
  std::array<std::array<double, kTimingFieldCount>, 2> values{};
  std::array<double, 2> step_min{{std::numeric_limits<double>::infinity(),
                                  std::numeric_limits<double>::infinity()}};
  std::array<double, 2> step_max{{0.0, 0.0}};
  std::array<std::array<double, kHistogramBuckets>, 2> step_histogram{};
  std::uint64_t displacement_rebuilds = 0;
  std::uint64_t routing_rebuilds = 0;
  double step_loop_wall = 0.0;
  double setup_host = 0.0;
  double setup_cell_neighbor_device = 0.0;
  double setup_nep_device = 0.0;
};

struct StepTrace {
  std::uint64_t begin_ns = 0;
  std::uint64_t decision_begin_ns = 0;
  std::uint64_t decision_end_ns = 0;
  std::uint64_t rebuild_begin_ns = 0;
  std::uint64_t rebuild_end_ns = 0;
  std::uint64_t halo_begin_ns = 0;
  std::uint64_t halo_end_ns = 0;
  std::uint64_t nep_begin_ns = 0;
  std::uint64_t nep_end_ns = 0;
  std::uint64_t thermo_end_ns = 0;
  std::uint64_t end_ns = 0;
  double pack_device_seconds = 0.0;
  double unpack_device_seconds = 0.0;
  double nep_device_seconds = 0.0;
};

struct StepTimingEvents {
  std::array<cudaEvent_t, 4> nep{};
  std::array<cudaEvent_t, 6> integration{};
  std::array<cudaEvent_t, 4> thermo{};
  P2pTimingEvents halo;
  TimedStepClass step_class = TimedStepClass::ordinary;
  bool thermo_computed = false;
  StepTrace trace;
  CommunicationVolume communication;
  std::uint64_t step = 0;
};

[[nodiscard]] inline std::uint64_t monotonic_ns()
{
  timespec stamp{};
  if (clock_gettime(CLOCK_MONOTONIC, &stamp) != 0) {
    throw std::runtime_error("read CLOCK_MONOTONIC for domain trace failed");
  }
  return static_cast<std::uint64_t>(stamp.tv_sec) * 1000000000ULL +
         static_cast<std::uint64_t>(stamp.tv_nsec);
}

[[nodiscard]] inline int timing_histogram_bucket(double seconds)
{
  // Powers of four from 1 us through roughly four seconds; the final bucket
  // also contains larger values. This is a bounded rank-step distribution,
  // not a claim of an exact percentile estimator.
  double upper = 1.0e-6;
  for (int bucket = 0; bucket < SegmentTiming::kHistogramBuckets - 1; ++bucket) {
    if (seconds < upper) return bucket;
    upper *= 4.0;
  }
  return SegmentTiming::kHistogramBuckets - 1;
}

inline void add_seconds(
    SegmentTiming& timing, TimedStepClass step_class, TimingField field, double seconds)
{
  timing.values[static_cast<int>(step_class)][field] += seconds;
}

[[nodiscard]] inline double elapsed_since(
    const std::chrono::steady_clock::time_point& start)
{
  return std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
}

[[nodiscard]] inline std::chrono::steady_clock::time_point begin_detailed_timing(
    bool enabled)
{
  return enabled ? std::chrono::steady_clock::now()
                 : std::chrono::steady_clock::time_point{};
}

[[nodiscard]] inline double event_seconds(cudaEvent_t begin, cudaEvent_t end)
{
  float milliseconds = 0.0f;
  if (const cudaError_t s = cudaEventElapsedTime(&milliseconds, begin, end); s != cudaSuccess)
    throw std::runtime_error(std::string("read domain timing event: ") + cudaGetErrorString(s));
  return static_cast<double>(milliseconds) * 1.0e-3;
}

inline void create_opaque_event(void*& handle, const char* operation)
{
  cudaEvent_t event = nullptr;
  if (const cudaError_t s = cudaEventCreate(&event); s != cudaSuccess)
    throw std::runtime_error(std::string(operation) + ": " + cudaGetErrorString(s));
  handle = reinterpret_cast<void*>(event);
}

inline void destroy_opaque_event(void* handle, const char* operation)
{
  if (const cudaError_t s = cudaEventDestroy(reinterpret_cast<cudaEvent_t>(handle)); s != cudaSuccess)
    throw std::runtime_error(std::string(operation) + ": " + cudaGetErrorString(s));
}

void log_segment_timing(
    const SegmentTiming& timing, std::uint64_t sequence, MpiRuntime& mpi);

void log_step_trace(
    int rank, std::uint64_t sequence, std::uint64_t step,
    TimedStepClass step_class, const StepTrace& trace,
    const P2pTimingEvents& halo, const CommunicationVolume& volume);

}  // namespace detail
}  // namespace dmgmd
