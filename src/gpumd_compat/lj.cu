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
DMG-MD compatibility implementation derived from GPUMD 5.9.1 (src/force/lj.cu).
Preserves GPUMD's unshifted cutoff Lennard-Jones arithmetic, float accumulation,
virial convention, and unit system while adding strict input validation,
box-change neighbor invalidation, and row-capacity overflow protection.
----------------------------------------------------------------------------*/

#include "lj.cuh"
#include "error.cuh"
#include "gpu_macro.cuh"

#include <cmath>
#include <cstdlib>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace gpumd_compat {

namespace {

constexpr int kBlockSizeForce = 128;

double parse_finite_double(
  const std::string& token,
  const char* filename,
  std::size_t line_no,
  const char* field_name)
{
  char* end = nullptr;
  const double value = std::strtod(token.c_str(), &end);
  if (end == token.c_str() || *end != '\0' || !std::isfinite(value)) {
    std::ostringstream oss;
    oss << filename << ':' << line_no << ": invalid " << field_name
        << " value '" << token << "' in LJ potential";
    throw std::runtime_error(oss.str());
  }
  return value;
}

__device__ void
find_p2_and_f2(float s6e4, float s12e4, float d12sq, float& p2, float& f2)
{
  float d12inv2 = 1.0f / d12sq;
  float d12inv6 = d12inv2 * d12inv2 * d12inv2;
  f2 = 6.0f * (s6e4 * d12inv6 - s12e4 * 2.0f * d12inv6 * d12inv6) * d12inv2;
  p2 = s12e4 * d12inv6 * d12inv6 - s6e4 * d12inv6;
}

__global__ void gpu_find_force_lj(
  LJ_Para lj,
  const int number_of_particles,
  const int N1,
  const int N2,
  const Box box,
  const int* g_neighbor_number,
  const int* g_neighbor_list,
  const int* g_type,
  const double* __restrict__ g_x,
  const double* __restrict__ g_y,
  const double* __restrict__ g_z,
  double* g_fx,
  double* g_fy,
  double* g_fz,
  double* g_virial,
  double* g_potential)
{
  int n1 = blockIdx.x * blockDim.x + threadIdx.x + N1;
  float s_fx = 0.0f;
  float s_fy = 0.0f;
  float s_fz = 0.0f;
  float s_pe = 0.0f;
  float s_sxx = 0.0f;
  float s_sxy = 0.0f;
  float s_sxz = 0.0f;
  float s_syx = 0.0f;
  float s_syy = 0.0f;
  float s_syz = 0.0f;
  float s_szx = 0.0f;
  float s_szy = 0.0f;
  float s_szz = 0.0f;

  if (n1 < N2) {
    int neighbor_number = g_neighbor_number[n1];
    int type1 = g_type[n1];
    double x1 = g_x[n1];
    double y1 = g_y[n1];
    double z1 = g_z[n1];

    for (int i1 = 0; i1 < neighbor_number; ++i1) {
      int n2 = g_neighbor_list[n1 + static_cast<size_t>(number_of_particles) * i1];
      int type2 = g_type[n2];

      float x12 = g_x[n2] - x1;
      float y12 = g_y[n2] - y1;
      float z12 = g_z[n2] - z1;
      apply_mic(box, x12, y12, z12);
      float d12sq = x12 * x12 + y12 * y12 + z12 * z12;

      float p2, f2;
      if (d12sq >= lj.cutoff_square[type1][type2]) {
        continue;
      }
      find_p2_and_f2(lj.s6e4[type1][type2], lj.s12e4[type1][type2], d12sq, p2, f2);

      // Treat two-body potential identically to GPUMD 5.9.1 src/force/lj.cu
      float f12x = f2 * x12 * 0.5f;
      float f12y = f2 * y12 * 0.5f;
      float f12z = f2 * z12 * 0.5f;
      float f21x = -f12x;
      float f21y = -f12y;
      float f21z = -f12z;

      s_fx += f12x - f21x;
      s_fy += f12y - f21y;
      s_fz += f12z - f21z;

      s_pe += p2 * 0.5f;
      s_sxx += x12 * f21x;
      s_sxy += x12 * f21y;
      s_sxz += x12 * f21z;
      s_syx += y12 * f21x;
      s_syy += y12 * f21y;
      s_syz += y12 * f21z;
      s_szx += z12 * f21x;
      s_szy += z12 * f21y;
      s_szz += z12 * f21z;
    }

    g_fx[n1] += s_fx;
    g_fy[n1] += s_fy;
    g_fz[n1] += s_fz;

    g_virial[n1 + 0 * number_of_particles] += s_sxx;
    g_virial[n1 + 1 * number_of_particles] += s_syy;
    g_virial[n1 + 2 * number_of_particles] += s_szz;
    g_virial[n1 + 3 * number_of_particles] += s_sxy;
    g_virial[n1 + 4 * number_of_particles] += s_sxz;
    g_virial[n1 + 5 * number_of_particles] += s_syz;
    g_virial[n1 + 6 * number_of_particles] += s_syx;
    g_virial[n1 + 7 * number_of_particles] += s_szx;
    g_virial[n1 + 8 * number_of_particles] += s_szy;

    g_potential[n1] += s_pe;
  }
}

__global__ void gpu_find_force_lj_on2(
  LJ_Para lj,
  const int number_of_particles,
  const int N1,
  const int N2,
  const Box box,
  const int* g_type,
  const double* __restrict__ g_x,
  const double* __restrict__ g_y,
  const double* __restrict__ g_z,
  double* g_fx,
  double* g_fy,
  double* g_fz,
  double* g_virial,
  double* g_potential)
{
  int n1 = blockIdx.x * blockDim.x + threadIdx.x + N1;
  float s_fx = 0.0f;
  float s_fy = 0.0f;
  float s_fz = 0.0f;
  float s_pe = 0.0f;
  float s_sxx = 0.0f;
  float s_sxy = 0.0f;
  float s_sxz = 0.0f;
  float s_syx = 0.0f;
  float s_syy = 0.0f;
  float s_syz = 0.0f;
  float s_szx = 0.0f;
  float s_szy = 0.0f;
  float s_szz = 0.0f;

  if (n1 < N2) {
    int type1 = g_type[n1];
    double x1 = g_x[n1];
    double y1 = g_y[n1];
    double z1 = g_z[n1];

    for (int n2 = 0; n2 < number_of_particles; ++n2) {
      if (n2 == n1) continue;
      int type2 = g_type[n2];

      float x12 = g_x[n2] - x1;
      float y12 = g_y[n2] - y1;
      float z12 = g_z[n2] - z1;
      apply_mic(box, x12, y12, z12);
      float d12sq = x12 * x12 + y12 * y12 + z12 * z12;

      float p2, f2;
      if (d12sq >= lj.cutoff_square[type1][type2]) {
        continue;
      }
      find_p2_and_f2(lj.s6e4[type1][type2], lj.s12e4[type1][type2], d12sq, p2, f2);

      float f12x = f2 * x12 * 0.5f;
      float f12y = f2 * y12 * 0.5f;
      float f12z = f2 * z12 * 0.5f;
      float f21x = -f12x;
      float f21y = -f12y;
      float f21z = -f12z;

      s_fx += f12x - f21x;
      s_fy += f12y - f21y;
      s_fz += f12z - f21z;

      s_pe += p2 * 0.5f;
      s_sxx += x12 * f21x;
      s_sxy += x12 * f21y;
      s_sxz += x12 * f21z;
      s_syx += y12 * f21x;
      s_syy += y12 * f21y;
      s_syz += y12 * f21z;
      s_szx += z12 * f21x;
      s_szy += z12 * f21y;
      s_szz += z12 * f21z;
    }

    g_fx[n1] += s_fx;
    g_fy[n1] += s_fy;
    g_fz[n1] += s_fz;

    g_virial[n1 + 0 * number_of_particles] += s_sxx;
    g_virial[n1 + 1 * number_of_particles] += s_syy;
    g_virial[n1 + 2 * number_of_particles] += s_szz;
    g_virial[n1 + 3 * number_of_particles] += s_sxy;
    g_virial[n1 + 4 * number_of_particles] += s_sxz;
    g_virial[n1 + 5 * number_of_particles] += s_syz;
    g_virial[n1 + 6 * number_of_particles] += s_syx;
    g_virial[n1 + 7 * number_of_particles] += s_szx;
    g_virial[n1 + 8 * number_of_particles] += s_szy;

    g_potential[n1] += s_pe;
  }
}

}  // namespace

LJ::LJ(const char* filename)
{
  std::ifstream input(filename);
  if (!input) {
    throw std::runtime_error(std::string("cannot open LJ potential file: ") + filename);
  }

  std::string line;
  if (!std::getline(input, line)) {
    throw std::runtime_error(std::string(filename) + ":1: empty LJ potential file");
  }
  const auto header = get_tokens(line);
  if (header.size() < 3 || header[0] != "lj") {
    throw std::runtime_error(std::string(filename) + ":1: expected 'lj <num_types> <symbols...>'");
  }
  const int num_types = std::atoi(header[1].c_str());
  if (num_types < 1 || num_types > LJ_MAX_TYPE ||
      static_cast<int>(header.size()) != num_types + 2) {
    std::ostringstream oss;
    oss << filename << ":1: LJ num_types must be in [1, " << LJ_MAX_TYPE
        << "] and match symbol count";
    throw std::runtime_error(oss.str());
  }
  num_types_ = num_types;

  rc = 0.0;
  std::size_t line_no = 1;
  for (int n = 0; n < num_types_; ++n) {
    for (int m = 0; m < num_types_; ++m) {
      std::vector<std::string> tokens;
      while (tokens.empty()) {
        if (!std::getline(input, line)) {
          std::ostringstream oss;
          oss << filename << ':' << (line_no + 1) << ": missing LJ pair parameters for ("
              << header[2 + n] << ", " << header[2 + m] << "); expected "
              << (num_types_ * num_types_) << " parameter lines";
          throw std::runtime_error(oss.str());
        }
        ++line_no;
        tokens = get_tokens(line);
      }
      if (tokens.size() != 3) {
        std::ostringstream oss;
        oss << filename << ':' << line_no << ": LJ pair (" << header[2 + n] << ", "
            << header[2 + m] << ") expected 3 values (epsilon sigma cutoff), got "
            << tokens.size();
        throw std::runtime_error(oss.str());
      }
      const double epsilon = parse_finite_double(tokens[0], filename, line_no, "epsilon");
      const double sigma = parse_finite_double(tokens[1], filename, line_no, "sigma");
      const double cutoff = parse_finite_double(tokens[2], filename, line_no, "cutoff");
      if (epsilon < 0.0 || sigma < 0.0 || cutoff <= 0.0) {
        std::ostringstream oss;
        oss << filename << ':' << line_no << ": LJ pair (" << header[2 + n] << ", "
            << header[2 + m] << ") requires epsilon >= 0, sigma >= 0, cutoff > 0";
        throw std::runtime_error(oss.str());
      }
      lj_para_.s6e4[n][m] = static_cast<float>(std::pow(sigma, 6.0) * epsilon * 4.0);
      lj_para_.s12e4[n][m] = static_cast<float>(std::pow(sigma, 12.0) * epsilon * 4.0);
      lj_para_.cutoff_square[n][m] = static_cast<float>(cutoff * cutoff);
      if (rc < cutoff) {
        rc = cutoff;
      }
    }
  }
}

LJ::~LJ(void) = default;

void LJ::allocate_workspace(int num_atoms)
{
  const int cap = num_atoms < max_neighbors_ ? (num_atoms > 1 ? num_atoms : 1) : max_neighbors_;
  neighbor_.initialize(rc, num_atoms, cap);
  overflow_flag_.resize(1);
  workspace_allocated_ = true;
}

void LJ::notify_box_changed()
{
  neighbor_.notify_box_changed();
}

void LJ::compute(
  Box& box,
  const GPU_Vector<int>& type,
  const GPU_Vector<double>& position_per_atom,
  GPU_Vector<double>& potential_per_atom,
  GPU_Vector<double>& force_per_atom,
  GPU_Vector<double>& virial_per_atom)
{
  const int number_of_atoms = static_cast<int>(type.size());
  if (!workspace_allocated_) {
    allocate_workspace(number_of_atoms);
  }
  const int grid_size = (N2 - N1 - 1) / kBlockSizeForce + 1;

  // Check if box is too small for cell-list construction (num_bins < 1 in any
  // periodic direction). For tiny boxes where floor(thickness / (0.5*(rc+skin))) < 1,
  // use direct O(N^2) MIC evaluation so small-box validation matches GPUMD.
  const double rc_build = rc + 1.0;  // matches Neighbor::skin = 1.0
  int num_bins[3];
  box.get_num_bins(0.5 * rc_build, num_bins);
  const bool box_too_small_for_cells =
    (box.pbc_x && num_bins[0] < 5) ||
    (box.pbc_y && num_bins[1] < 5) ||
    (box.pbc_z && num_bins[2] < 5);

  if (box_too_small_for_cells) {
    gpu_find_force_lj_on2<<<grid_size, kBlockSizeForce>>>(
      lj_para_,
      number_of_atoms,
      N1,
      N2,
      box,
      type.data(),
      position_per_atom.data(),
      position_per_atom.data() + number_of_atoms,
      position_per_atom.data() + number_of_atoms * 2,
      force_per_atom.data(),
      force_per_atom.data() + number_of_atoms,
      force_per_atom.data() + 2 * number_of_atoms,
      virial_per_atom.data(),
      potential_per_atom.data());
    GPU_CHECK_KERNEL
    return;
  }

  neighbor_.find_neighbor_global(rc, box, type, position_per_atom);

  gpu_find_force_lj<<<grid_size, kBlockSizeForce>>>(
    lj_para_,
    number_of_atoms,
    N1,
    N2,
    box,
    neighbor_.NN.data(),
    neighbor_.NL.data(),
    type.data(),
    position_per_atom.data(),
    position_per_atom.data() + number_of_atoms,
    position_per_atom.data() + number_of_atoms * 2,
    force_per_atom.data(),
    force_per_atom.data() + number_of_atoms,
    force_per_atom.data() + 2 * number_of_atoms,
    virial_per_atom.data(),
    potential_per_atom.data());
  GPU_CHECK_KERNEL
}

}  // namespace gpumd_compat
