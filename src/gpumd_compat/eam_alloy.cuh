/*
    Copyright 2017 Zheyong Fan and GPUMD development team
    This file is part of GPUMD.
    GPUMD is free software: you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation, either version 3 of the License, or
    (at your option) any later version.
    GPUMD is distributed in the hope that it will be useful,
    but WITHOUT ANY WARRANTY; without even the implied warranty of
    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
    GNU General Public License for more details.
    You should have received a copy of the GNU General Public License
    along with GPUMD.  If not, see <http://www.gnu.org/licenses/>.
*/

/*----------------------------------------------------------------------------
DMG-MD compatibility implementation derived from GPUMD 5.9.1
(src/force/eam_alloy.cuh). Provides single-GPU tabulated EAM/alloy (setfl)
force evaluation with LAMMPS-style Hermite cubic spline interpolation,
explicit neighbor-capacity overflow checking, and box-change invalidation.
----------------------------------------------------------------------------*/

#pragma once

#include "neighbor.cuh"
#include "potential.cuh"

#include <string>
#include <vector>

namespace gpumd_compat {

struct EAMAlloyData {
  GPU_Vector<float4> F_rho_g;
  GPU_Vector<float4> rho_r_g;
  GPU_Vector<float4> phi_r_g;
  GPU_Vector<float> d_F_rho_i_g;

  int Nelements = 0;
  std::vector<std::string> elements_list;
  int nrho = 0;
  float drho = 0.0f;
  int nr = 0;
  float dr = 0.0f;
  float rc = 0.0f;
};

class EAMAlloy : public Potential
{
public:
  using Potential::compute;

  explicit EAMAlloy(const char* filename, int max_neighbor = 400);
  ~EAMAlloy(void) override;

  void allocate_workspace(int num_atoms);

  void compute(
    Box& box,
    const GPU_Vector<int>& type,
    const GPU_Vector<double>& position,
    GPU_Vector<double>& potential,
    GPU_Vector<double>& force,
    GPU_Vector<double>& virial) override;

  void notify_box_changed() override;

  int max_neighbor() const noexcept { return max_neighbor_; }

private:
  void parse_file(const char* filename);
  void update_neighbors_guarded(
    Box& box,
    const GPU_Vector<int>& type,
    const GPU_Vector<double>& position_per_atom);

  EAMAlloyData eam_data_{};
  std::vector<float4> F_rho_host_;
  std::vector<float4> rho_r_host_;
  std::vector<float4> phi_r_host_;

  int max_neighbor_ = 400;
  double skin_ = 1.0;
  bool workspace_allocated_ = false;
  bool force_rebuild_ = true;

  GPU_Vector<int> NN_;
  GPU_Vector<int> NL_;
  GPU_Vector<int> cell_count_;
  GPU_Vector<int> cell_count_sum_;
  GPU_Vector<int> cell_contents_;
  GPU_Vector<double> x0_;
  GPU_Vector<double> y0_;
  GPU_Vector<double> z0_;
  GPU_Vector<int> overflow_flag_;
  GPU_Vector<int> moved_flag_;
};

}  // namespace gpumd_compat
