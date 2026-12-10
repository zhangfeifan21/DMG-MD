#pragma once

#include "dmgmd/model.hpp"
#include "dmgmd/mpi_runtime.hpp"
#include "dmgmd/run_ir.hpp"

#include <string>

namespace dmgmd {

void run_replicated(
    const RunProgram& program,
    Model model,
    const PotentialMetadata& potential_metadata,
    const std::string& potential_filename,
    const std::string& executable,
    MpiRuntime& mpi);

}  // namespace dmgmd
