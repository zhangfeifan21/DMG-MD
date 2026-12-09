#include "dmgmd_build_identity.hpp"
#include "dmgmd/input_error.hpp"
#include "dmgmd/model.hpp"
#include "dmgmd/mpi_runtime.hpp"
#include "dmgmd/run_ir.hpp"
#include "dmgmd/runtime.hpp"

#include <cstdlib>
#include <iostream>
#include <string>
#include <string_view>
#include <variant>

namespace {

constexpr char usage[] = "Usage: dmg-md [--help | --version | --probe-mpi-environment]\n";

std::string describe_input_error(const dmgmd::InputError& error)
{
  std::string message = error.what();
  const auto& location = error.location();
  if (!location.file.empty()) {
    message += " at " + location.file;
    if (location.line != 0) message += ':' + std::to_string(location.line);
  }
  if (!location.text.empty()) message += " [" + location.text + ']';
  return message;
}

}  // namespace

int main(int argc, char** argv)
{
  const std::string_view option = argc == 2 ? argv[1] : "";
  if (option == "--help") {
    std::cout << usage
              << "  dmg-md                 Run a single-rank simulation using run.in and model.xyz.\n"
                 "  mpirun -n N dmg-md     Run the same input on N MPI ranks, one GPU per rank.\n"
                 "  --probe-mpi-environment  Check devices and communication without simulation input.\n"
                 "  --version              Show the build version and source identity.\n"
                 "Exit status: 0 success, 1 input or runtime failure, 2 invalid arguments.\n";
    return EXIT_SUCCESS;
  }
  if (option == "--version") {
    std::cout << DMGMD_BUILD_IDENTITY << '\n';
    return EXIT_SUCCESS;
  }
  // The acceptance runner invokes this mode before staging any MD input.  It
  // exercises the exact startup/device/backend path used by a real job, which
  // keeps Open MPI/UCX failures separate from parser, NEP, and trajectory bugs.
  const bool environment_probe = option == "--probe-mpi-environment";
  if (argc > 1 && !environment_probe) {
    if (argc == 2) {
      std::cerr << "Unknown option: " << argv[1] << '\n';
    } else {
      std::cerr << "Unexpected argument: " << argv[2] << '\n';
    }
    std::cerr << usage;
    return 2;
  }
  try {
    dmgmd::MpiRuntime mpi(argc, argv);
    try {
      if (environment_probe) {
        mpi.initialize_device();
        if (mpi.is_root()) {
          std::cout << "DMGMD_MPI_ENVIRONMENT status=passed stack=OpenMPI+UCX"
                    << " backend=" << mpi.backend_name() << '\n';
        }
        return EXIT_SUCCESS;
      }
      const dmgmd::RunProgram program = dmgmd::parse_run_file("run.in");
      const dmgmd::PotentialCommand* declaration = nullptr;
      for (const dmgmd::Command& command : program.commands) {
        if (const auto* potential = std::get_if<dmgmd::PotentialCommand>(&command.data)) {
          if (declaration) {
            throw dmgmd::InputError(
                command.source,
                "multiple potential commands are unsupported in the replicated runtime");
          }
          declaration = potential;
        }
      }
      if (!declaration) {
        throw dmgmd::InputError(
            dmgmd::SourceLocation{"run.in", 0, {}},
            "run.in does not contain a potential command");
      }

      const dmgmd::PotentialMetadata potential =
          dmgmd::load_potential_metadata(declaration->filename, declaration->max_neighbor);
      dmgmd::Model model = dmgmd::parse_model_file("model.xyz", potential);
      if (potential.version == "lj" || potential.version == "eam/alloy") {
        std::string message = "recognized " + potential.version + " potential";
        if (potential.max_neighbor) {
          message += " (max_neighbor=" + std::to_string(*potential.max_neighbor) + ")";
        }
        throw dmgmd::InputError({declaration->filename, 1, {}},
            message + "; force evaluation is not implemented in this build");
      }
      dmgmd::run_replicated(program, std::move(model), declaration->filename, argv[0], mpi);
      return EXIT_SUCCESS;
    } catch (const dmgmd::InputError& error) {
      mpi.report_error("input", describe_input_error(error));
      if (mpi.world_size() > 1) mpi.abort(EXIT_FAILURE);
      return EXIT_FAILURE;
    } catch (const std::exception& error) {
      mpi.report_error("runtime", error.what());
      if (mpi.world_size() > 1) mpi.abort(EXIT_FAILURE);
      return EXIT_FAILURE;
    }
  } catch (const std::exception& error) {
    std::cerr << "dmg-md MPI startup error: " << error.what() << '\n';
    return EXIT_FAILURE;
  }
}
