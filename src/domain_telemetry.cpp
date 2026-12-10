#include "domain_telemetry.hpp"

#include <iomanip>
#include <iostream>
#include <sstream>
#include <unistd.h>

namespace dmgmd {
namespace detail {

void log_segment_timing(
    const SegmentTiming& timing, std::uint64_t sequence, MpiRuntime& mpi)
{
  constexpr int extra_count = 10 + 2 * SegmentTiming::kHistogramBuckets;
  constexpr int count = 2 * kTimingFieldCount + extra_count;
  std::array<double, count> local{};
  std::array<double, count> sums{};
  std::array<double, count> minima{};
  std::array<double, count> maxima{};
  int cursor = 0;
  for (int step_class = 0; step_class < 2; ++step_class) {
    for (int field = 0; field < kTimingFieldCount; ++field) {
      local[cursor++] = timing.values[step_class][field];
    }
  }
  for (int step_class = 0; step_class < 2; ++step_class) {
    const double minimum = timing.step_min[step_class];
    local[cursor++] = std::isfinite(minimum) ? -minimum :
                      -std::numeric_limits<double>::infinity();
    local[cursor++] = timing.step_max[step_class];
  }
  local[cursor++] = static_cast<double>(timing.displacement_rebuilds);
  local[cursor++] = static_cast<double>(timing.routing_rebuilds);
  local[cursor++] = timing.step_loop_wall;
  local[cursor++] = timing.setup_host;
  local[cursor++] = timing.setup_cell_neighbor_device;
  local[cursor++] = timing.setup_nep_device;
  for (int step_class = 0; step_class < 2; ++step_class) {
    for (double bucket_count : timing.step_histogram[step_class]) {
      local[cursor++] = bucket_count;
    }
  }
  mpi.reduce_sum_min_max_doubles(
      local.data(), sums.data(), minima.data(), maxima.data(), count);
  if (!mpi.is_root()) return;
  const char* names[2] = {"ordinary", "rebuild"};
  const int ranks = mpi.world_size();
  for (int step_class = 0; step_class < 2; ++step_class) {
    const int base = step_class * kTimingFieldCount;
    const double step_count = maxima[base + kCount];
    const auto mean = [&](TimingField field) {
      return sums[base + field] / static_cast<double>(ranks);
    };
    const auto average_per_step = [&](TimingField field) {
      return step_count > 0.0 ? mean(field) / step_count : 0.0;
    };
    const auto stage = [&](TimingField field, const char* name) {
      std::cout << ' ' << name << "_seconds_per_step_rank_mean="
                << average_per_step(field)
                << ' ' << name << "_seconds_rank_min_total="
                << minima[base + field]
                << ' ' << name << "_seconds_rank_max_total="
                << maxima[base + field];
    };
    const int extrema_base = 2 * kTimingFieldCount + step_class * 2;
    std::cout << std::fixed << std::setprecision(9)
              << "DMGMD_DOMAIN_TIMING sequence=" << sequence
              << " class=" << names[step_class]
              << " count=" << static_cast<std::uint64_t>(step_count)
              << " step_seconds_rank_mean=" << average_per_step(kStepWall)
              << " step_seconds_rank_min_total=" << minima[base + kStepWall]
              << " step_seconds_rank_max_total=" << maxima[base + kStepWall]
              << " step_seconds_observed_min="
              << (step_count > 0.0 ? -maxima[extrema_base] : 0.0)
              << " step_seconds_observed_max="
              << (step_count > 0.0 ? maxima[extrema_base + 1] : 0.0);
    stage(kDecision, "decision");
    stage(kMigration, "migration");
    stage(kMembershipLayout, "membership_layout");
    stage(kAllocationUpload, "allocation_upload");
    stage(kHaloPackDevice, "halo_pack_device");
    stage(kHaloTransferWait, "halo_transfer_wait");
    stage(kHaloUnpackDevice, "halo_unpack_device");
    stage(kCellNeighborDevice, "cell_neighbor_device");
    stage(kNepDevice, "nep_device");
    stage(kIntegrationDevice, "integration_device");
    stage(kThermoDevice, "thermo_device");
    stage(kIntegrationHost, "integration_host");
    stage(kThermoHost, "thermo_host");
    stage(kScientificOutputHost, "scientific_output_host");
    std::cout << " scientific_output_host_seconds_rank0_total="
              << timing.values[step_class][kScientificOutputHost];
    stage(kMpiWait, "mpi_wait");
    stage(kRemainingHost, "remaining_host");
    std::cout << '\n';
  }
  const int reason_base = 2 * kTimingFieldCount + 4;
  std::cout << "DMGMD_DOMAIN_REBUILD_REASONS sequence=" << sequence
            << " displacement=" << static_cast<std::uint64_t>(maxima[reason_base])
            << " routing=" << static_cast<std::uint64_t>(maxima[reason_base + 1])
            << '\n';
  std::cout << "DMGMD_DOMAIN_TIMING_SEGMENT sequence=" << sequence
            << " step_loop_seconds_rank_mean="
            << sums[reason_base + 2] / static_cast<double>(ranks)
            << " step_loop_seconds_rank_min=" << minima[reason_base + 2]
            << " step_loop_seconds_rank_max=" << maxima[reason_base + 2]
            << '\n';
  const int setup_base = reason_base + 3;
  std::cout << "DMGMD_DOMAIN_TIMING_SETUP sequence=" << sequence
            << " count=1"
            << " host_seconds_rank_mean="
            << sums[setup_base] / static_cast<double>(ranks)
            << " host_seconds_rank_min=" << minima[setup_base]
            << " host_seconds_rank_max=" << maxima[setup_base]
            << " cell_neighbor_device_seconds_rank_mean="
            << sums[setup_base + 1] / static_cast<double>(ranks)
            << " cell_neighbor_device_seconds_rank_min=" << minima[setup_base + 1]
            << " cell_neighbor_device_seconds_rank_max=" << maxima[setup_base + 1]
            << " nep_device_seconds_rank_mean="
            << sums[setup_base + 2] / static_cast<double>(ranks)
            << " nep_device_seconds_rank_min=" << minima[setup_base + 2]
            << " nep_device_seconds_rank_max=" << maxima[setup_base + 2]
            << '\n';
  const int histogram_base = setup_base + 3;
  for (int step_class = 0; step_class < 2; ++step_class) {
    std::cout << "DMGMD_DOMAIN_TIMING_HISTOGRAM sequence=" << sequence
              << " class=" << names[step_class]
              << " unit=seconds bounds=";
    double upper = 1.0e-6;
    for (int bucket = 0; bucket < SegmentTiming::kHistogramBuckets; ++bucket) {
      if (bucket != 0) std::cout << ',';
      if (bucket == SegmentTiming::kHistogramBuckets - 1) {
        std::cout << "inf";
      } else {
        std::cout << upper;
        upper *= 4.0;
      }
    }
    std::cout << " counts=";
    const int offset = histogram_base +
                       step_class * SegmentTiming::kHistogramBuckets;
    for (int bucket = 0; bucket < SegmentTiming::kHistogramBuckets; ++bucket) {
      if (bucket != 0) std::cout << ',';
      std::cout << static_cast<std::uint64_t>(sums[offset + bucket]);
    }
    std::cout << '\n';
  }
  std::cout.flush();
}

void log_step_trace(
    int rank, std::uint64_t sequence, std::uint64_t step,
    TimedStepClass step_class, const StepTrace& trace,
    const P2pTimingEvents& halo, const CommunicationVolume& volume)
{
  std::ostringstream line;
  line << std::fixed << std::setprecision(9)
       << "DMGMD_DOMAIN_TRACE rank=" << rank << " pid=" << getpid()
       << " sequence=" << sequence << " step=" << step
       << " class=" << (step_class == TimedStepClass::ordinary ? "ordinary" : "rebuild")
       << " clock=CLOCK_MONOTONIC"
       << " begin_ns=" << trace.begin_ns
       << " decision_begin_ns=" << trace.decision_begin_ns
       << " decision_end_ns=" << trace.decision_end_ns
       << " rebuild_begin_ns=" << trace.rebuild_begin_ns
       << " rebuild_end_ns=" << trace.rebuild_end_ns
       << " halo_begin_ns=" << trace.halo_begin_ns
       << " halo_end_ns=" << trace.halo_end_ns
       << " nep_begin_ns=" << trace.nep_begin_ns
       << " nep_end_ns=" << trace.nep_end_ns
       << " thermo_end_ns=" << trace.thermo_end_ns
       << " end_ns=" << trace.end_ns
       << " pack_enqueue_begin_ns=" << halo.pack_enqueue_begin_ns
       << " pack_enqueue_end_ns=" << halo.pack_enqueue_end_ns
       << " d2h_begin_ns=" << halo.d2h_begin_ns
       << " d2h_end_ns=" << halo.d2h_end_ns
       << " input_sync_begin_ns=" << halo.input_sync_begin_ns
       << " input_sync_end_ns=" << halo.input_sync_end_ns
       << " mpi_post_begin_ns=" << halo.mpi_post_begin_ns
       << " mpi_waitall_begin_ns=" << halo.mpi_waitall_begin_ns
       << " mpi_waitall_end_ns=" << halo.mpi_waitall_end_ns
       << " h2d_begin_ns=" << halo.h2d_begin_ns
       << " h2d_end_ns=" << halo.h2d_end_ns
       << " output_sync_begin_ns=" << halo.output_sync_begin_ns
       << " output_sync_end_ns=" << halo.output_sync_end_ns
       << " unpack_enqueue_begin_ns=" << halo.unpack_enqueue_begin_ns
       << " unpack_enqueue_end_ns=" << halo.unpack_enqueue_end_ns
       << " pack_device_seconds=" << trace.pack_device_seconds
       << " unpack_device_seconds=" << trace.unpack_device_seconds
       << " nep_device_seconds=" << trace.nep_device_seconds
       << " halo_send_bytes_local=" << volume.halo_send_bytes_local
       << " halo_recv_bytes_local=" << volume.halo_recv_bytes_local
       << " migration_send_bytes_local=" << volume.migration_send_bytes_local
       << " migration_recv_bytes_local=" << volume.migration_recv_bytes_local
       << " control_send_bytes_local=" << volume.control_send_bytes_local
       << " control_recv_bytes_local=" << volume.control_recv_bytes_local
       << " collective_calls=" << volume.collective_calls
       << " mpi_input_bytes_global=" << volume.mpi_input_bytes_global
       << " mpi_output_bytes_global=" << volume.mpi_output_bytes_global
       << " mpi_call_seconds_local=" << volume.mpi_wait_seconds_local;
  std::cout << line.str() << '\n';
}

}  // namespace detail
}  // namespace dmgmd
