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
(src/force/eam_alloy.cu). Preserves GPUMD's Hermite cubic spline interpolation,
p-clamping, linear extrapolation above rhomax, and force/virial kernels, while
adding strict setfl table validation and hard neighbor-overflow checks before
force evaluation.
----------------------------------------------------------------------------*/

#include "eam_alloy.cuh"
#include "error.cuh"
#include "gpu_macro.cuh"

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace gpumd_compat {

namespace {

constexpr int kBlockSizeForce = 256;
constexpr int kBlockSizeNeighbor = 256;

void compute_lammps_spline(float h, const std::vector<float>& y, std::vector<float4>& out)
{
  const int n = static_cast<int>(y.size());
  out.assign(n, make_float4(0.0f, 0.0f, 0.0f, 0.0f));
  if (n < 2) return;

  std::vector<float> fp(n, 0.0f);
  fp[0] = y[1] - y[0];
  fp[n - 1] = y[n - 1] - y[n - 2];
  if (n >= 3) {
    fp[1] = 0.5f * (y[2] - y[0]);
    fp[n - 2] = 0.5f * (y[n - 1] - y[n - 3]);
  }
  for (int m = 2; m <= n - 3; ++m) {
    fp[m] = ((y[m - 2] - y[m + 2]) + 8.0f * (y[m + 1] - y[m - 1])) / 12.0f;
  }

  const float inv_h = 1.0f / h;
  const float inv_h2 = inv_h * inv_h;
  const float inv_h3 = inv_h2 * inv_h;

  for (int m = 0; m <= n - 2; ++m) {
    float dy = y[m + 1] - y[m];
    float B2 = 3.0f * dy - 2.0f * fp[m] - fp[m + 1];
    float B3 = fp[m] + fp[m + 1] - 2.0f * dy;
    out[m].x = y[m];
    out[m].y = fp[m] * inv_h;
    out[m].z = B2 * inv_h2;
    out[m].w = B3 * inv_h3;
  }
  out[n - 1].x = y[n - 1];
  out[n - 1].y = fp[n - 1] * inv_h;
}

__device__ inline float
spline_value(int i, float dx, int type, const float4* __restrict__ coef, int stride)
{
  float4 c = __ldg(&coef[type * stride + i]);
  return c.x + (c.y + (c.z + c.w * dx) * dx) * dx;
}

__device__ inline float
spline_deriv(int i, float dx, int type, const float4* __restrict__ coef, int stride)
{
  float4 c = __ldg(&coef[type * stride + i]);
  return c.y + (2.0f * c.z + 3.0f * c.w * dx) * dx;
}

__device__ inline float pair_value(
  int i,
  float dx,
  int i_type,
  int j_type,
  int Nelements,
  const float4* __restrict__ coef,
  int stride)
{
  float4 c = __ldg(&coef[(i_type * Nelements + j_type) * stride + i]);
  return c.x + (c.y + (c.z + c.w * dx) * dx) * dx;
}

__device__ inline void pair_value_and_deriv(
  int i,
  float dx,
  int i_type,
  int j_type,
  int Nelements,
  const float4* __restrict__ coef,
  int stride,
  float& val,
  float& der)
{
  float4 c = __ldg(&coef[(i_type * Nelements + j_type) * stride + i]);
  val = c.x + (c.y + (c.z + c.w * dx) * dx) * dx;
  der = c.y + (2.0f * c.z + 3.0f * c.w * dx) * dx;
}

__device__ void get_eam_cell_offset_range(
  const int pbc, const int num_bins, int& begin, int& end)
{
  if (pbc) {
    const int count = num_bins < 5 ? num_bins : 5;
    begin = -(count / 2);
    end = begin + count;
  } else {
    begin = 0;
    end = 1;
  }
}

__global__ void gpu_check_eam_displacement(
  const Box box,
  const int N,
  const double d2,
  const double* __restrict__ x_old,
  const double* __restrict__ y_old,
  const double* __restrict__ z_old,
  const double* __restrict__ x_new,
  const double* __restrict__ y_new,
  const double* __restrict__ z_new,
  int* moved_flag)
{
  const int n = blockIdx.x * blockDim.x + threadIdx.x;
  if (n < N) {
    float dx = x_new[n] - x_old[n];
    float dy = y_new[n] - y_old[n];
    float dz = z_new[n] - z_old[n];
    apply_mic(box, dx, dy, dz);
    if ((dx * dx + dy * dy + dz * dz) > d2) {
      *moved_flag = 1;
    }
  }
}

__global__ void gpu_save_eam_xyz0(
  const int N,
  const double* __restrict__ x,
  const double* __restrict__ y,
  const double* __restrict__ z,
  double* x0,
  double* y0,
  double* z0)
{
  const int n = blockIdx.x * blockDim.x + threadIdx.x;
  if (n < N) {
    x0[n] = x[n];
    y0[n] = y[n];
    z0[n] = z[n];
  }
}

__global__ void gpu_find_neighbor_eam_cell_guarded(
  const Box box,
  const int N,
  const int* __restrict__ cell_counts,
  const int* __restrict__ cell_count_sum,
  const int* __restrict__ cell_contents,
  int* NN,
  int* NL,
  const double* __restrict__ x,
  const double* __restrict__ y,
  const double* __restrict__ z,
  const int nx,
  const int ny,
  const int nz,
  const double rc_inv,
  const float cutoff_square,
  const int MN,
  int* overflow_flag)
{
  const int n1 = blockIdx.x * blockDim.x + threadIdx.x;
  if (n1 >= N) return;

  int count = 0;
  const double x1 = x[n1];
  const double y1 = y[n1];
  const double z1 = z[n1];
  int cell_id, cell_id_x, cell_id_y, cell_id_z;
  find_cell_id(box, x1, y1, z1, rc_inv, nx, ny, nz, cell_id_x, cell_id_y, cell_id_z, cell_id);

  int z_begin, z_end, y_begin, y_end, x_begin, x_end;
  get_eam_cell_offset_range(box.pbc_z, nz, z_begin, z_end);
  get_eam_cell_offset_range(box.pbc_y, ny, y_begin, y_end);
  get_eam_cell_offset_range(box.pbc_x, nx, x_begin, x_end);

  for (int k = z_begin; k < z_end; ++k) {
    for (int j = y_begin; j < y_end; ++j) {
      for (int i = x_begin; i < x_end; ++i) {
        int neighbor_cell = cell_id + k * nx * ny + j * nx + i;
        if (cell_id_x + i < 0)
          neighbor_cell += nx;
        else if (cell_id_x + i >= nx)
          neighbor_cell -= nx;
        if (cell_id_y + j < 0)
          neighbor_cell += ny * nx;
        else if (cell_id_y + j >= ny)
          neighbor_cell -= ny * nx;
        if (cell_id_z + k < 0)
          neighbor_cell += nz * ny * nx;
        else if (cell_id_z + k >= nz)
          neighbor_cell -= nz * ny * nx;

        const int num_atoms_neighbor_cell = cell_counts[neighbor_cell];
        const int num_atoms_previous_cells = cell_count_sum[neighbor_cell];

        for (int m = 0; m < num_atoms_neighbor_cell; ++m) {
          const int n2 = cell_contents[num_atoms_previous_cells + m];
          if (n1 != n2) {
            float x12 = x[n2] - x1;
            float y12 = y[n2] - y1;
            float z12 = z[n2] - z1;
            apply_mic(box, x12, y12, z12);
            const float d2 = x12 * x12 + y12 * y12 + z12 * z12;
            if (d2 < cutoff_square) {
              if (count < MN) {
                NL[static_cast<size_t>(N) * count + n1] = n2;
              } else {
                atomicMax(overflow_flag, count + 1);
              }
              ++count;
            }
          }
        }
      }
    }
  }
  NN[n1] = count;
}

__global__ void gpu_find_neighbor_eam_on2_guarded(
  const Box box,
  const int N,
  int* NN,
  int* NL,
  const double* __restrict__ x,
  const double* __restrict__ y,
  const double* __restrict__ z,
  const float cutoff_square,
  const int MN,
  int* overflow_flag)
{
  const int n1 = blockIdx.x * blockDim.x + threadIdx.x;
  if (n1 >= N) return;

  int count = 0;
  const double x1 = x[n1];
  const double y1 = y[n1];
  const double z1 = z[n1];

  for (int n2 = 0; n2 < N; ++n2) {
    if (n2 == n1) continue;
    float x12 = x[n2] - x1;
    float y12 = y[n2] - y1;
    float z12 = z[n2] - z1;
    apply_mic(box, x12, y12, z12);
    const float d2 = x12 * x12 + y12 * y12 + z12 * z12;
    if (d2 < cutoff_square) {
      if (count < MN) {
        NL[static_cast<size_t>(N) * count + n1] = n2;
      } else {
        atomicMax(overflow_flag, count + 1);
      }
      ++count;
    }
  }
  NN[n1] = count;
}

__global__ void find_force_eam_step1(
  const int N,
  const int N1,
  const int N2,
  const Box box,
  const int* __restrict__ g_NN_global,
  const int* __restrict__ g_NL_global,
  const int* __restrict__ g_type,
  const int nr,
  const int nrho,
  const int Nelements,
  const float rc,
  const float dr,
  const float dr_inv,
  const float drho,
  const float drho_inv,
  const float4* __restrict__ F_rho_coef,
  const float4* __restrict__ rho_r_coef,
  const float4* __restrict__ phi_r_coef,
  float* d_F_rho_i,
  const double* __restrict__ g_x,
  const double* __restrict__ g_y,
  const double* __restrict__ g_z,
  double* g_pe)
{
  int n1 = blockIdx.x * blockDim.x + threadIdx.x + N1;

  if (n1 < N2) {
    int NN = g_NN_global[n1];
    double x1 = g_x[n1];
    double y1 = g_y[n1];
    double z1 = g_z[n1];
    const int i_type = g_type[n1];
    float rho = 0.0f;
    float pe_local = 0.0f;

    for (int i1 = 0; i1 < NN; ++i1) {
      int n2 = g_NL_global[n1 + static_cast<size_t>(N) * i1];
      float x12 = g_x[n2] - x1;
      float y12 = g_y[n2] - y1;
      float z12 = g_z[n2] - z1;
      apply_mic(box, x12, y12, z12);
      float d12 = sqrtf(x12 * x12 + y12 * y12 + z12 * z12);
      if (d12 <= rc) {
        const int j_type = g_type[n2];

        int ii = static_cast<int>(d12 * dr_inv);
        if (ii > nr - 2) ii = nr - 2;
        float dx = d12 - ii * dr;

        float z2 = pair_value(ii, dx, i_type, j_type, Nelements, phi_r_coef, nr);
        pe_local += (z2 / d12) * 0.5f;
        rho += spline_value(ii, dx, j_type, rho_r_coef, nr);
      }
    }

    const float rhomax = (nrho - 1) * drho;
    int jj = static_cast<int>(rho * drho_inv);
    if (jj > nrho - 2) jj = nrho - 2;
    if (jj < 0) jj = 0;
    float dx_F = rho - jj * drho;
    if (dx_F > drho) dx_F = drho;
    if (dx_F < 0.0f) dx_F = 0.0f;
    float4 Fc = __ldg(&F_rho_coef[i_type * nrho + jj]);
    float F_val = Fc.x + (Fc.y + (Fc.z + Fc.w * dx_F) * dx_F) * dx_F;
    float fp_local = Fc.y + (2.0f * Fc.z + 3.0f * Fc.w * dx_F) * dx_F;
    if (rho > rhomax) {
      F_val += fp_local * (rho - rhomax);
    }
    g_pe[n1] += pe_local + F_val;
    d_F_rho_i[n1] = fp_local;
  }
}

__global__ void find_force_eam_step2(
  const int N,
  const int N1,
  const int N2,
  const Box box,
  const int* __restrict__ g_NN,
  const int* __restrict__ g_NL,
  const int* __restrict__ g_type,
  const int nr,
  const int Nelements,
  const float rc,
  const float dr,
  const float dr_inv,
  const float4* __restrict__ rho_r_coef,
  const float4* __restrict__ phi_r_coef,
  const float* __restrict__ d_F_rho_i,
  const double* __restrict__ g_x,
  const double* __restrict__ g_y,
  const double* __restrict__ g_z,
  double* g_fx,
  double* g_fy,
  double* g_fz,
  double* g_virial)
{
  int n1 = blockIdx.x * blockDim.x + threadIdx.x + N1;

  if (n1 < N2) {
    int NN = g_NN[n1];
    double x1 = g_x[n1];
    double y1 = g_y[n1];
    double z1 = g_z[n1];
    const int i_type = g_type[n1];
    float Fp1 = __ldg(&d_F_rho_i[n1]);

    float fx_sum = 0.0f, fy_sum = 0.0f, fz_sum = 0.0f;
    float vxx = 0.0f, vyy = 0.0f, vzz = 0.0f;
    float vxy = 0.0f, vxz = 0.0f, vyz = 0.0f;

    for (int i1 = 0; i1 < NN; ++i1) {
      int n2 = g_NL[n1 + static_cast<size_t>(N) * i1];
      float xij = g_x[n2] - x1;
      float yij = g_y[n2] - y1;
      float zij = g_z[n2] - z1;
      apply_mic(box, xij, yij, zij);
      float r = sqrtf(xij * xij + yij * yij + zij * zij);
      if (r <= rc) {
        const int j_type = __ldg(&g_type[n2]);
        float Fp2 = __ldg(&d_F_rho_i[n2]);

        int ii = static_cast<int>(r * dr_inv);
        if (ii > nr - 2) ii = nr - 2;
        float dx = r - ii * dr;

        float rinv = 1.0f / r;
        float z2, dz2_dr;
        pair_value_and_deriv(ii, dx, i_type, j_type, Nelements, phi_r_coef, nr, z2, dz2_dr);
        float phi_ij = z2 * rinv;
        float d_phi_r_i = (dz2_dr - phi_ij) * rinv;

        float d_F_i = spline_deriv(ii, dx, j_type, rho_r_coef, nr) * Fp1;
        float d_F_j = spline_deriv(ii, dx, i_type, rho_r_coef, nr) * Fp2;

        float fij = d_phi_r_i + d_F_i + d_F_j;
        float fx = fij * xij * rinv;
        float fy = fij * yij * rinv;
        float fz = fij * zij * rinv;

        fx_sum += fx;
        fy_sum += fy;
        fz_sum += fz;

        vxx -= fx * xij * 0.5f;
        vyy -= fy * yij * 0.5f;
        vzz -= fz * zij * 0.5f;
        vxy -= fx * yij * 0.5f;
        vxz -= fx * zij * 0.5f;
        vyz -= fy * zij * 0.5f;
      }
    }

    g_fx[n1] += fx_sum;
    g_fy[n1] += fy_sum;
    g_fz[n1] += fz_sum;
    g_virial[n1 + 0 * N] += vxx;
    g_virial[n1 + 1 * N] += vyy;
    g_virial[n1 + 2 * N] += vzz;
    g_virial[n1 + 3 * N] += vxy;
    g_virial[n1 + 4 * N] += vxz;
    g_virial[n1 + 5 * N] += vyz;
    g_virial[n1 + 6 * N] += vxy;
    g_virial[n1 + 7 * N] += vxz;
    g_virial[n1 + 8 * N] += vyz;
  }
}

int parse_strict_int(const std::string& tok, const char* filename, std::size_t line_no, const char* what)
{
  char* end = nullptr;
  const long val = std::strtol(tok.c_str(), &end, 10);
  if (end == tok.c_str() || *end != '\0') {
    std::ostringstream oss;
    oss << filename << ':' << line_no << ": invalid integer for " << what << " ('" << tok << "')";
    throw std::runtime_error(oss.str());
  }
  return static_cast<int>(val);
}

double parse_strict_double(const std::string& tok, const char* filename, std::size_t line_no, const char* what)
{
  char* end = nullptr;
  const double val = std::strtod(tok.c_str(), &end);
  if (end == tok.c_str() || *end != '\0' || !std::isfinite(val)) {
    std::ostringstream oss;
    oss << filename << ':' << line_no << ": invalid finite number for " << what << " ('" << tok << "')";
    throw std::runtime_error(oss.str());
  }
  return val;
}

}  // namespace

EAMAlloy::EAMAlloy(const char* filename, int max_neighbor)
    : max_neighbor_(max_neighbor)
{
  if (max_neighbor_ < 1 || max_neighbor_ > 1024) {
    throw std::runtime_error("eam/alloy max_neighbor must be in [1, 1024]");
  }
  parse_file(filename);
}

EAMAlloy::~EAMAlloy(void) = default;

void EAMAlloy::parse_file(const char* filename)
{
  std::ifstream file(filename);
  if (!file.is_open()) {
    throw std::runtime_error(std::string("cannot open eam/alloy potential file: ") + filename);
  }
  std::vector<std::string> lines;
  std::string line;
  while (std::getline(file, line)) {
    lines.push_back(line);
  }
  if (lines.size() < 6) {
    std::ostringstream oss;
    oss << filename << ": truncated eam/alloy setfl file (expected at least 6 lines, got "
        << lines.size() << ")";
    throw std::runtime_error(oss.str());
  }

  // Line 4 (index 3): Nelements sym_1 ... sym_N
  const auto elem_tokens = get_tokens(lines[3]);
  if (elem_tokens.size() < 2) {
    throw std::runtime_error(std::string(filename) + ":4: invalid setfl element declaration");
  }
  eam_data_.Nelements = parse_strict_int(elem_tokens[0], filename, 4, "Nelements");
  if (eam_data_.Nelements < 1 ||
      static_cast<int>(elem_tokens.size()) != eam_data_.Nelements + 1) {
    throw std::runtime_error(std::string(filename) + ":4: setfl element count mismatch");
  }
  eam_data_.elements_list.assign(elem_tokens.begin() + 1, elem_tokens.end());

  // Line 5 (index 4): nrho drho nr dr rc
  const auto grid_tokens = get_tokens(lines[4]);
  if (grid_tokens.size() < 5) {
    throw std::runtime_error(
      std::string(filename) + ":5: setfl grid line requires 5 values (nrho drho nr dr rc)");
  }
  eam_data_.nrho = parse_strict_int(grid_tokens[0], filename, 5, "nrho");
  const double drho_d = parse_strict_double(grid_tokens[1], filename, 5, "drho");
  eam_data_.nr = parse_strict_int(grid_tokens[2], filename, 5, "nr");
  const double dr_d = parse_strict_double(grid_tokens[3], filename, 5, "dr");
  const double rc_d = parse_strict_double(grid_tokens[4], filename, 5, "rc");
  if (eam_data_.nrho < 2 || eam_data_.nr < 2 || drho_d <= 0.0 || dr_d <= 0.0 || rc_d <= 0.0) {
    std::ostringstream oss;
    oss << filename << ":5: invalid eam/alloy setfl grid parameters (require nrho>=2, nr>=2, drho>0, dr>0, rc>0)";
    throw std::runtime_error(oss.str());
  }
  eam_data_.drho = static_cast<float>(drho_d);
  eam_data_.dr = static_cast<float>(dr_d);
  eam_data_.rc = static_cast<float>(rc_d);
  rc = rc_d;

  std::vector<float> F_rho(static_cast<size_t>(eam_data_.Nelements) * eam_data_.nrho, 0.0f);
  std::vector<float> rho_r(static_cast<size_t>(eam_data_.Nelements) * eam_data_.nr, 0.0f);
  std::vector<float> phi_r(
    static_cast<size_t>(eam_data_.Nelements) * eam_data_.Nelements * eam_data_.nr, 0.0f);

  int line_idx = 5;
  auto read_section = [&](float* dst, int n_values, const std::string& label) {
    int count = 0;
    while (count < n_values && line_idx < static_cast<int>(lines.size())) {
      std::istringstream iss(lines[line_idx]);
      std::string tok;
      while (iss >> tok && count < n_values) {
        const double v = parse_strict_double(tok, filename, static_cast<std::size_t>(line_idx + 1), label.c_str());
        dst[count++] = static_cast<float>(v);
      }
      line_idx++;
    }
    if (count < n_values) {
      std::ostringstream oss;
      oss << filename << ':' << (line_idx + 1) << ": truncated eam/alloy table in " << label
          << " (read " << count << " of " << n_values << " values)";
      throw std::runtime_error(oss.str());
    }
  };

  for (int i = 0; i < eam_data_.Nelements; ++i) {
    if (line_idx >= static_cast<int>(lines.size())) {
      std::ostringstream oss;
      oss << filename << ':' << (line_idx + 1) << ": missing setfl element header for "
          << eam_data_.elements_list[i];
      throw std::runtime_error(oss.str());
    }
    line_idx++;  // per-element info line
    read_section(
      F_rho.data() + static_cast<size_t>(i) * eam_data_.nrho,
      eam_data_.nrho,
      "F(rho) for " + eam_data_.elements_list[i]);
    read_section(
      rho_r.data() + static_cast<size_t>(i) * eam_data_.nr,
      eam_data_.nr,
      "rho(r) for " + eam_data_.elements_list[i]);
  }

  for (int i = 0; i < eam_data_.Nelements; ++i) {
    for (int j = 0; j <= i; ++j) {
      read_section(
        phi_r.data() + (static_cast<size_t>(i) * eam_data_.Nelements + j) * eam_data_.nr,
        eam_data_.nr,
        "r*phi(r) for " + eam_data_.elements_list[i] + "-" + eam_data_.elements_list[j]);
      if (i != j) {
        for (int k = 0; k < eam_data_.nr; ++k) {
          size_t idx_ij = (static_cast<size_t>(i) * eam_data_.Nelements + j) * eam_data_.nr + k;
          size_t idx_ji = (static_cast<size_t>(j) * eam_data_.Nelements + i) * eam_data_.nr + k;
          phi_r[idx_ji] = phi_r[idx_ij];
        }
      }
    }
  }

  F_rho_host_.resize(static_cast<size_t>(eam_data_.Nelements) * eam_data_.nrho);
  rho_r_host_.resize(static_cast<size_t>(eam_data_.Nelements) * eam_data_.nr);
  phi_r_host_.resize(static_cast<size_t>(eam_data_.Nelements) * eam_data_.Nelements * eam_data_.nr);

  for (int i = 0; i < eam_data_.Nelements; ++i) {
    std::vector<float> y(
      F_rho.begin() + static_cast<size_t>(i) * eam_data_.nrho,
      F_rho.begin() + static_cast<size_t>(i + 1) * eam_data_.nrho);
    std::vector<float4> coef;
    compute_lammps_spline(eam_data_.drho, y, coef);
    std::copy(coef.begin(), coef.end(), F_rho_host_.begin() + static_cast<size_t>(i) * eam_data_.nrho);
  }
  for (int i = 0; i < eam_data_.Nelements; ++i) {
    std::vector<float> y(
      rho_r.begin() + static_cast<size_t>(i) * eam_data_.nr,
      rho_r.begin() + static_cast<size_t>(i + 1) * eam_data_.nr);
    std::vector<float4> coef;
    compute_lammps_spline(eam_data_.dr, y, coef);
    std::copy(coef.begin(), coef.end(), rho_r_host_.begin() + static_cast<size_t>(i) * eam_data_.nr);
  }
  for (int i = 0; i < eam_data_.Nelements; ++i) {
    for (int j = 0; j < eam_data_.Nelements; ++j) {
      const size_t base = (static_cast<size_t>(i) * eam_data_.Nelements + j) * eam_data_.nr;
      std::vector<float> y(phi_r.begin() + base, phi_r.begin() + base + eam_data_.nr);
      std::vector<float4> coef;
      compute_lammps_spline(eam_data_.dr, y, coef);
      std::copy(coef.begin(), coef.end(), phi_r_host_.begin() + base);
    }
  }
}

void EAMAlloy::allocate_workspace(int num_atoms)
{
  eam_data_.F_rho_g.resize(F_rho_host_.size());
  eam_data_.rho_r_g.resize(rho_r_host_.size());
  eam_data_.phi_r_g.resize(phi_r_host_.size());
  eam_data_.F_rho_g.copy_from_host(F_rho_host_.data(), F_rho_host_.size());
  eam_data_.rho_r_g.copy_from_host(rho_r_host_.data(), rho_r_host_.size());
  eam_data_.phi_r_g.copy_from_host(phi_r_host_.data(), phi_r_host_.size());

  eam_data_.d_F_rho_i_g.resize(num_atoms);
  NN_.resize(num_atoms);
  NL_.resize(static_cast<size_t>(num_atoms) * max_neighbor_);
  cell_count_.resize(num_atoms);
  cell_count_sum_.resize(num_atoms);
  cell_contents_.resize(num_atoms);
  x0_.resize(num_atoms);
  y0_.resize(num_atoms);
  z0_.resize(num_atoms);
  overflow_flag_.resize(1);
  moved_flag_.resize(1);
  force_rebuild_ = true;
  workspace_allocated_ = true;
}

void EAMAlloy::notify_box_changed()
{
  force_rebuild_ = true;
}

void EAMAlloy::update_neighbors_guarded(
  Box& box,
  const GPU_Vector<int>& type,
  const GPU_Vector<double>& position_per_atom)
{
  const int N = static_cast<int>(type.size());
  const double* x = position_per_atom.data();
  const double* y = position_per_atom.data() + N;
  const double* z = position_per_atom.data() + 2 * N;

  bool need_rebuild = force_rebuild_;
  if (!need_rebuild) {
    int zero = 0;
    moved_flag_.copy_from_host(&zero, 1);
    const double d2 = skin_ * skin_ * 0.25;
    gpu_check_eam_displacement<<<(N - 1) / kBlockSizeNeighbor + 1, kBlockSizeNeighbor>>>(
      box, N, d2, x0_.data(), y0_.data(), z0_.data(), x, y, z, moved_flag_.data());
    GPU_CHECK_KERNEL
    int moved = 0;
    moved_flag_.copy_to_host(&moved, 1);
    need_rebuild = (moved != 0);
  }

  if (!need_rebuild) return;

  const double rc_build = rc + skin_;
  const double rc_cell = 0.5 * rc_build;
  int num_bins[3];
  box.get_num_bins(rc_cell, num_bins);
  const bool use_on2 =
    (box.pbc_x && num_bins[0] < 1) ||
    (box.pbc_y && num_bins[1] < 1) ||
    (box.pbc_z && num_bins[2] < 1);

  int zero = 0;
  overflow_flag_.copy_from_host(&zero, 1);

  const int grid_size = (N - 1) / kBlockSizeNeighbor + 1;
  if (use_on2) {
    gpu_find_neighbor_eam_on2_guarded<<<grid_size, kBlockSizeNeighbor>>>(
      box, N, NN_.data(), NL_.data(), x, y, z,
      static_cast<float>(rc_build * rc_build), max_neighbor_, overflow_flag_.data());
    GPU_CHECK_KERNEL
  } else {
    find_cell_list(
      rc_cell, num_bins, box, position_per_atom, cell_count_, cell_count_sum_, cell_contents_);
    gpu_find_neighbor_eam_cell_guarded<<<grid_size, kBlockSizeNeighbor>>>(
      box, N, cell_count_.data(), cell_count_sum_.data(), cell_contents_.data(),
      NN_.data(), NL_.data(), x, y, z,
      num_bins[0], num_bins[1], num_bins[2], 2.0 / rc_build,
      static_cast<float>(rc_build * rc_build), max_neighbor_, overflow_flag_.data());
    GPU_CHECK_KERNEL
  }

  int max_observed = 0;
  overflow_flag_.copy_to_host(&max_observed, 1);
  if (max_observed > 0) {
    std::ostringstream oss;
    oss << "eam/alloy neighbor list overflow: an atom has " << max_observed
        << " neighbors within rc+skin=" << rc_build
        << " A, exceeding max_neighbor=" << max_neighbor_
        << "; increase max_neighbor in 'potential <file> <max_neighbor>' (up to 1024)";
    throw std::runtime_error(oss.str());
  }

  gpu_save_eam_xyz0<<<grid_size, kBlockSizeNeighbor>>>(
    N, x, y, z, x0_.data(), y0_.data(), z0_.data());
  GPU_CHECK_KERNEL
  force_rebuild_ = false;
}

void EAMAlloy::compute(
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

  update_neighbors_guarded(box, type, position_per_atom);

  const int grid_size = (N2 - N1 - 1) / kBlockSizeForce + 1;
  eam_data_.d_F_rho_i_g.fill(0.0f);

  find_force_eam_step1<<<grid_size, kBlockSizeForce>>>(
    number_of_atoms,
    N1,
    N2,
    box,
    NN_.data(),
    NL_.data(),
    type.data(),
    eam_data_.nr,
    eam_data_.nrho,
    eam_data_.Nelements,
    eam_data_.rc,
    eam_data_.dr,
    1.0f / eam_data_.dr,
    eam_data_.drho,
    1.0f / eam_data_.drho,
    eam_data_.F_rho_g.data(),
    eam_data_.rho_r_g.data(),
    eam_data_.phi_r_g.data(),
    eam_data_.d_F_rho_i_g.data(),
    position_per_atom.data(),
    position_per_atom.data() + number_of_atoms,
    position_per_atom.data() + number_of_atoms * 2,
    potential_per_atom.data());
  GPU_CHECK_KERNEL

  find_force_eam_step2<<<grid_size, kBlockSizeForce>>>(
    number_of_atoms,
    N1,
    N2,
    box,
    NN_.data(),
    NL_.data(),
    type.data(),
    eam_data_.nr,
    eam_data_.Nelements,
    eam_data_.rc,
    eam_data_.dr,
    1.0f / eam_data_.dr,
    eam_data_.rho_r_g.data(),
    eam_data_.phi_r_g.data(),
    eam_data_.d_F_rho_i_g.data(),
    position_per_atom.data(),
    position_per_atom.data() + number_of_atoms,
    position_per_atom.data() + number_of_atoms * 2,
    force_per_atom.data(),
    force_per_atom.data() + number_of_atoms,
    force_per_atom.data() + 2 * number_of_atoms,
    virial_per_atom.data());
  GPU_CHECK_KERNEL
}

}  // namespace gpumd_compat
