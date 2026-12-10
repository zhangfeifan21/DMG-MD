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
DMG-MD compatibility implementation derived from GPUMD 5.9.1 (src/force/lj.cuh).
Provides unshifted cutoff Lennard-Jones pair potential evaluation on a single
GPU via Potential::compute and Neighbor::find_neighbor_global.
----------------------------------------------------------------------------*/

#pragma once

#include "neighbor.cuh"
#include "potential.cuh"

#include <string>
#include <vector>

namespace gpumd_compat {

constexpr int LJ_MAX_TYPE = 10;

struct LJ_Para {
  float s6e4[LJ_MAX_TYPE][LJ_MAX_TYPE];
  float s12e4[LJ_MAX_TYPE][LJ_MAX_TYPE];
  float cutoff_square[LJ_MAX_TYPE][LJ_MAX_TYPE];
};

class LJ : public Potential
{
public:
  using Potential::compute;
  explicit LJ(const char* filename);
  ~LJ(void) override;

  void allocate_workspace(int num_atoms);

  void compute(
    Box& box,
    const GPU_Vector<int>& type,
    const GPU_Vector<double>& position,
    GPU_Vector<double>& potential,
    GPU_Vector<double>& force,
    GPU_Vector<double>& virial) override;

  void notify_box_changed() override;

  int num_types() const noexcept { return num_types_; }
  const LJ_Para& params() const noexcept { return lj_para_; }

private:
  LJ_Para lj_para_{};
  Neighbor neighbor_;
  int num_types_ = 0;
  int max_neighbors_ = 700;
  bool workspace_allocated_ = false;
  GPU_Vector<int> overflow_flag_;
};

}  // namespace gpumd_compat
