add_executable(dmgmd_run_parser_tests unit/run_parser_tests.cpp)
target_link_libraries(dmgmd_run_parser_tests PRIVATE dmgmd_input)
add_test(NAME dmgmd.run_parser COMMAND $<TARGET_FILE:dmgmd_run_parser_tests>)

add_executable(dmgmd_ensemble_control_tests unit/ensemble_control_tests.cpp)
target_link_libraries(dmgmd_ensemble_control_tests PRIVATE dmgmd_ensemble_control)
add_test(NAME dmgmd.ensemble_control COMMAND $<TARGET_FILE:dmgmd_ensemble_control_tests>)

add_executable(dmgmd_model_parser_tests unit/model_parser_tests.cpp)
target_link_libraries(dmgmd_model_parser_tests PRIVATE dmgmd_input)
target_compile_definitions(dmgmd_model_parser_tests PRIVATE
  DMGMD_SOURCE_DIR="${PROJECT_SOURCE_DIR}"
)
add_test(NAME dmgmd.model_parser COMMAND $<TARGET_FILE:dmgmd_model_parser_tests>)

add_executable(dmgmd_spatial_ownership_tests unit/spatial_ownership_tests.cpp)
target_include_directories(dmgmd_spatial_ownership_tests PRIVATE ${PROJECT_SOURCE_DIR}/include)
add_test(NAME dmgmd.spatial_ownership COMMAND $<TARGET_FILE:dmgmd_spatial_ownership_tests>)

add_executable(dmgmd_domain_layout_tests unit/domain_layout_tests.cpp)
target_include_directories(dmgmd_domain_layout_tests PRIVATE ${PROJECT_SOURCE_DIR}/include)
add_test(NAME dmgmd.domain_layout COMMAND $<TARGET_FILE:dmgmd_domain_layout_tests>)

add_executable(dmgmd_domain_partition_tests unit/domain_partition_tests.cpp)
target_include_directories(dmgmd_domain_partition_tests PRIVATE ${PROJECT_SOURCE_DIR}/src)
add_test(NAME dmgmd.domain_partition COMMAND $<TARGET_FILE:dmgmd_domain_partition_tests>)

add_executable(dmgmd_domain_neighbor_cuda_tests gpu/domain_neighbor_cuda_tests.cu)
target_link_libraries(dmgmd_domain_neighbor_cuda_tests PRIVATE gpumd_compat CUDA::cudart)
target_compile_definitions(dmgmd_domain_neighbor_cuda_tests PRIVATE DMGMD_SOURCE_DIR="${PROJECT_SOURCE_DIR}")
add_test(
  NAME dmgmd.domain_neighbor_cuda
  COMMAND $<TARGET_FILE:dmgmd_domain_neighbor_cuda_tests>
)
set_tests_properties(dmgmd.domain_neighbor_cuda PROPERTIES SKIP_RETURN_CODE 77)

find_package(Python3 3.10 REQUIRED COMPONENTS Interpreter)
add_test(NAME dmgmd.potential_inputs
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/unit/test_potential_inputs.py
          $<TARGET_FILE:dmg-md>)
add_test(NAME dmgmd.cli_login_node
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/unit/test_cli.py
          $<TARGET_FILE:dmg-md> ${PROJECT_BINARY_DIR}/generated/build-identity.txt)

add_test(NAME dmgmd.npt_manifest
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/npt/test_manifest.py)
add_test(NAME dmgmd.npt_statistics
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/npt/test_statistics.py)
set_tests_properties(dmgmd.npt_statistics PROPERTIES
  ENVIRONMENT "DMGMD_ACF_HELPER=$<TARGET_FILE:dmgmd_autocorrelation>"
)
add_test(NAME dmgmd.npt_paired_confirmation_math
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/npt/test_paired_confirmation_math.py)
add_test(NAME dmgmd.npt_paired_confirmation_integration
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/npt/test_paired_confirmation_integration.py)
set_tests_properties(
  dmgmd.npt_paired_confirmation_math
  dmgmd.npt_paired_confirmation_integration
  PROPERTIES ENVIRONMENT "PYTHONDONTWRITEBYTECODE=1"
)
add_test(NAME dmgmd.pressure_oracle_cpu
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/thermo/test_pressure_oracle.py
)
add_executable(dmgmd_pressure_writer_tests thermo/pressure_writer_tests.cu)
target_include_directories(dmgmd_pressure_writer_tests PRIVATE
  ${PROJECT_SOURCE_DIR}/include ${PROJECT_SOURCE_DIR}/src)
target_link_libraries(dmgmd_pressure_writer_tests PRIVATE dmgmd_runtime)
add_test(NAME dmgmd.pressure_writer COMMAND $<TARGET_FILE:dmgmd_pressure_writer_tests>)
add_executable(dmgmd_box_control_tests gpu/box_control_tests.cu)
target_include_directories(dmgmd_box_control_tests PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_link_libraries(dmgmd_box_control_tests PRIVATE dmgmd_runtime)
add_test(NAME dmgmd.box_control COMMAND $<TARGET_FILE:dmgmd_box_control_tests>)
set_tests_properties(dmgmd.box_control PROPERTIES SKIP_RETURN_CODE 77)
add_executable(dmgmd_owned_box_control_tests unit/owned_box_control_tests.cu)
target_link_libraries(dmgmd_owned_box_control_tests PRIVATE dmgmd_runtime)
add_test(NAME dmgmd.owned_box_control COMMAND $<TARGET_FILE:dmgmd_owned_box_control_tests>)
set_tests_properties(dmgmd.owned_box_control PROPERTIES SKIP_RETURN_CODE 77)
add_executable(dmgmd_owned_box_preflight_tests mpi/owned_box_preflight_tests.cu)
target_link_libraries(dmgmd_owned_box_preflight_tests PRIVATE dmgmd_runtime)
add_executable(dmgmd_domain_owned_thermo_poison_tests mpi/domain_owned_thermo_poison_tests.cu)
target_link_libraries(dmgmd_domain_owned_thermo_poison_tests PRIVATE dmgmd_runtime)
set_target_properties(dmgmd_domain_owned_thermo_poison_tests PROPERTIES CUDA_SEPARABLE_COMPILATION ON)
add_executable(dmgmd_domain_scr_scalar_mpi npt/domain_scr_scalar_mpi.cpp)
target_link_libraries(dmgmd_domain_scr_scalar_mpi PRIVATE dmgmd_ensemble_control MPI::MPI_CXX)
add_library(dmgmd_domain_npt_pmpi SHARED npt/domain_npt_pmpi.cpp)
target_link_libraries(dmgmd_domain_npt_pmpi PRIVATE MPI::MPI_CXX)
add_test(NAME dmgmd.three_material_scr_pilot
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/npt/test_three_material_scr_pilot.py)
add_test(NAME dmgmd.domain_npt_geometry_oracle
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/npt/test_domain_geometry_oracle.py)
add_test(NAME dmgmd.domain_npt_rounding_cell_oracle
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/npt/test_domain_rounding_cell_oracle.py)
add_test(NAME dmgmd.domain_npt_runner
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/npt/test_domain_npt_runner.py)
add_test(NAME dmgmd.domain_npt_contracts_runner
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/npt/test_domain_npt_contracts_runner.py)
add_test(NAME dmgmd.domain_npt_migration_runner
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/npt/test_domain_npt_migration.py)
add_test(NAME dmgmd.domain_npt_affine_cache_runner
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/npt/test_domain_affine_cache_runner.py)
add_test(NAME dmgmd.domain_npt_statistics
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/npt/test_domain_statistics.py)
add_test(NAME dmgmd.domain_npt_statistics_integration
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/npt/test_domain_statistics_integration.py)
add_test(NAME dmgmd.domain_npt_statistics_proofs
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/npt/test_domain_statistics_proofs.py)
add_test(NAME dmgmd.domain_npt_statistics_batch
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/npt/test_domain_statistics_batch.py)
add_test(NAME dmgmd.domain_npt_pressure_oracle
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/npt/test_domain_pressure_oracle.py)
add_executable(dmgmd_box_control_host_tests unit/box_control_host_tests.cu)
target_link_libraries(dmgmd_box_control_host_tests PRIVATE dmgmd_runtime)
add_test(NAME dmgmd.box_control_host COMMAND $<TARGET_FILE:dmgmd_box_control_host_tests>)
add_executable(dmgmd_m2a_npt_guard_tests unit/m2a_npt_guard_tests.cu)
target_include_directories(dmgmd_m2a_npt_guard_tests PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_link_libraries(dmgmd_m2a_npt_guard_tests PRIVATE dmgmd_runtime)
add_test(NAME dmgmd.m2a_npt_guard COMMAND $<TARGET_FILE:dmgmd_m2a_npt_guard_tests>)
add_executable(dmgmd_nhc_fixture thermostats/nhc_fixture.cpp)
target_link_libraries(dmgmd_nhc_fixture PRIVATE dmgmd_ensemble_control)
add_test(NAME dmgmd.nhc_fixture
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/thermostats/check_nhc_fixture.py
          --candidate $<TARGET_FILE:dmgmd_nhc_fixture>)
add_executable(dmgmd_svr_fixture thermostats/svr_fixture.cpp)
target_link_libraries(dmgmd_svr_fixture PRIVATE dmgmd_ensemble_control)
add_test(NAME dmgmd.svr_fixture
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/thermostats/check_svr_fixture.py
          --candidate $<TARGET_FILE:dmgmd_svr_fixture>)
add_executable(dmgmd_harmonic_sampler thermostats/harmonic_sampler.cpp)
target_link_libraries(dmgmd_harmonic_sampler PRIVATE dmgmd_ensemble_control)
add_executable(dmgmd_autocorrelation thermostats/autocorrelation.cpp)
add_test(NAME dmgmd.thermostat_statistics
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/thermostats/test_statistics.py)
set_tests_properties(dmgmd.thermostat_statistics PROPERTIES
  ENVIRONMENT "DMGMD_ACF_HELPER=$<TARGET_FILE:dmgmd_autocorrelation>")
add_library(dmgmd_ensemble_factor_probe SHARED thermostats/scalar_broadcast_probe.cpp)
target_link_libraries(dmgmd_ensemble_factor_probe PRIVATE MPI::MPI_CXX)

add_test(
  NAME dmgmd.long_nve_analysis
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/long_nve/test_long_nve.py
)

add_test(
  NAME dmgmd.benchmark_analysis
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/benchmark/test_benchmark.py
)

add_test(NAME dmgmd.lammps_npt_pilot
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/benchmark/test_lammps_npt_pilot.py)

add_test(NAME dmgmd.paired_job_timing
  COMMAND ${Python3_EXECUTABLE} -m unittest discover -s ${CMAKE_CURRENT_SOURCE_DIR}/benchmark
          -p test_paired_*.py)

add_test(
  NAME dmgmd.cpu_sampling
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/benchmark/test_cpu_sampling.py
)

add_test(NAME dmgmd.cpu_binding
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/benchmark/test_cpu_binding.py)
add_test(NAME dmgmd.overlap_o5_analysis
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/benchmark/test_overlap_o5.py)
add_test(NAME dmgmd.overlap_o6_analysis
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/benchmark/test_overlap_o6.py)
add_test(NAME dmgmd.overlap_o65_analysis
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/benchmark/test_overlap_o65.py)
add_test(NAME dmgmd.overlap_o7_analysis
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/benchmark/test_overlap_o7.py)
add_test(NAME dmgmd.overlap_o8_analysis
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/benchmark/test_overlap_o8.py)
add_test(NAME dmgmd.overlap_o85_analysis
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/benchmark/test_overlap_o85.py)
add_test(NAME dmgmd.overlap_o86_analysis
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/benchmark/test_overlap_o86.py)
add_test(NAME dmgmd.overlap_o9_analysis
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/benchmark/test_overlap_o9.py)

add_test(
  NAME dmgmd.lammps_reference
  COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/lammps_reference/test_lammps_reference.py
)

# Launched by tests/mpi/run_halo_lifecycle.py after the GPU environment gate.
# Link wrappers inject transport errors only into this test executable.
add_executable(dmgmd_mpi_halo_lifecycle_tests mpi/mpi_halo_lifecycle_tests.cu)
target_link_libraries(dmgmd_mpi_halo_lifecycle_tests PRIVATE dmgmd_runtime)
target_link_options(dmgmd_mpi_halo_lifecycle_tests PRIVATE
  -Wl,--wrap=MPI_Isend -Wl,--wrap=MPI_Waitall -Wl,--wrap=MPI_Testall
  -Wl,--wrap=cudaEventSynchronize -Wl,--wrap=cudaMemcpyAsync)

# Same production runtime/main, with test-only controlled MPI completion delay.
add_executable(dmgmd_overlap_schedule_tests $<TARGET_OBJECTS:dmgmd_cli_main> mpi/overlap_schedule_wrappers.cpp)
target_link_libraries(dmgmd_overlap_schedule_tests PRIVATE dmgmd_runtime)
target_link_options(dmgmd_overlap_schedule_tests PRIVATE
  -Wl,--wrap=MPI_Isend -Wl,--wrap=MPI_Irecv -Wl,--wrap=MPI_Waitall
  -Wl,--wrap=cudaEventCreate -Wl,--wrap=cudaEventRecord)

# Actual collective witnesses for O7; launched after the GPU environment gate.
add_library(dmgmd_cache_decision_probe SHARED mpi/cache_decision_wrappers.cpp)
target_link_libraries(dmgmd_cache_decision_probe PRIVATE MPI::MPI_CXX)

add_library(dmgmd_thermo_demand_probe SHARED mpi/thermo_demand_wrappers.cpp)
target_link_libraries(dmgmd_thermo_demand_probe PRIVATE MPI::MPI_CXX)
