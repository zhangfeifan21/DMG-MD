#include "dmgmd/mpi_runtime.hpp"

#include <cmath>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <stdexcept>

namespace dmgmd {

void MpiRuntime::log_step_communication(
    std::uint64_t step,
    const CommunicationVolume& volume) const
{
  if (!is_root()) return;
  if (step % communication_log_interval() != 0) return;
  std::cout << "DMGMD_COMM step=" << step << " backend=" << backend_name()
            << " collective_calls=" << volume.collective_calls
            << " mpi_input_bytes_global=" << volume.mpi_input_bytes_global
            << " mpi_output_bytes_global=" << volume.mpi_output_bytes_global
            << " device_to_host_bytes_global=" << volume.device_to_host_bytes_global
            << " host_to_device_bytes_global=" << volume.host_to_device_bytes_global
            << " output_download_bytes=" << volume.output_download_bytes
            << " p2p_calls=" << volume.p2p_calls
            << " halo_send_bytes_local=" << volume.halo_send_bytes_local
            << " halo_recv_bytes_local=" << volume.halo_recv_bytes_local
            << " migration_send_bytes_local=" << volume.migration_send_bytes_local
            << " migration_recv_bytes_local=" << volume.migration_recv_bytes_local
            << " control_send_bytes_local=" << volume.control_send_bytes_local
            << " control_recv_bytes_local=" << volume.control_recv_bytes_local << "\n";
  std::cout.flush();
}

void MpiRuntime::log_step_domain_communication(
    std::uint64_t step,
    const CommunicationVolume& volume) const
{
  if (step % communication_log_interval() != 0) return;
  std::cout << "DMGMD_DOMAIN_COMM rank=" << world_rank() << " step=" << step
            << " backend=" << backend_name()
            << " p2p_calls=" << volume.p2p_calls
            << " halo_send_bytes_local=" << volume.halo_send_bytes_local
            << " halo_recv_bytes_local=" << volume.halo_recv_bytes_local
            << " migration_send_bytes_local=" << volume.migration_send_bytes_local
            << " migration_recv_bytes_local=" << volume.migration_recv_bytes_local
            << " control_send_bytes_local=" << volume.control_send_bytes_local
            << " control_recv_bytes_local=" << volume.control_recv_bytes_local << "\n";
  std::cout.flush();
}

void MpiRuntime::log_timing(
    const char* phase,
    std::uint64_t sequence,
    std::uint64_t steps,
    std::size_t atoms,
    double elapsed_seconds) const
{
  if (phase == nullptr || phase[0] == 0) {
    throw std::invalid_argument("timing phase must not be empty");
  }
  if (!std::isfinite(elapsed_seconds) || elapsed_seconds < 0.0) {
    throw std::invalid_argument("timing duration must be finite and non-negative");
  }
  double sum = 0.0;
  double minimum = 0.0;
  double maximum = 0.0;
  reduce_sum_min_max_doubles(&elapsed_seconds, &sum, &minimum, &maximum, 1);
  if (!is_root()) return;

  const double mean = sum / static_cast<double>(world_size());
  const double atom_steps =
      static_cast<double>(atoms) * static_cast<double>(steps);
  const double throughput = maximum > 0.0 ? atom_steps / maximum : 0.0;
  std::ostringstream line;
  line << std::fixed << std::setprecision(9)
       << "DMGMD_TIMING phase=" << phase
       << " sequence=" << sequence
       << " steps=" << steps
       << " atoms=" << atoms
       << " ranks=" << world_size()
       << " backend=" << backend_name()
       << " seconds_min=" << minimum
       << " seconds_mean=" << mean
       << " seconds_max=" << maximum
       << " global_atom_steps_per_second=" << throughput;
  std::cout << line.str() << "\n";
  std::cout.flush();
}

}  // namespace dmgmd
