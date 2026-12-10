#pragma once

#include <cuda_runtime.h>

namespace dmgmd {
namespace detail {

// Two concrete owned-atom addressing adapters behind the shared stepping kernels:
//   - IndexedOwned: replicated-full mode (indirect slot list owned_indices[item])
//   - PrefixRange:  local-domain mode (contiguous prefix [0, owned_count))
struct IndexedOwned {
  const int* indices;
  __device__ __forceinline__ int operator()(int item) const { return indices[item]; }
};

struct PrefixRange {
  __device__ __forceinline__ int operator()(int item) const { return item; }
};

// Unified Velocity-Verlet kernel; epoch_displacement is nullptr in replicated-full mode.
// Bit-for-bit identical per-atom arithmetic across both execution modes.
template <typename OwnedMap>
__global__ void velocity_verlet_owned(
    bool first_half,
    OwnedMap owned_map,
    int owned_count,
    int stride,
    double time_step,
    const double* mass,
    double* position,
    double* velocity,
    const double* force,
    double* epoch_displacement = nullptr)
{
  const int item = blockIdx.x * blockDim.x + threadIdx.x;
  if (item >= owned_count) {
    return;
  }
  const int atom = owned_map(item);
  const double half = time_step * 0.5;
  const double inverse_mass = 1.0 / mass[atom];
  double vx = velocity[atom] + force[atom] * inverse_mass * half;
  double vy = velocity[stride + atom] + force[stride + atom] * inverse_mass * half;
  double vz = velocity[2 * stride + atom] + force[2 * stride + atom] * inverse_mass * half;
  velocity[atom] = vx;
  velocity[stride + atom] = vy;
  velocity[2 * stride + atom] = vz;
  if (first_half) {
    const double dx = vx * time_step;
    const double dy = vy * time_step;
    const double dz = vz * time_step;
    position[atom] += dx;
    position[stride + atom] += dy;
    position[2 * stride + atom] += dz;
    if (epoch_displacement != nullptr) {
      epoch_displacement[atom] += dx;
      epoch_displacement[stride + atom] += dy;
      epoch_displacement[2 * stride + atom] += dz;
    }
  }
}

template <typename OwnedMap>
__global__ void update_unwrapped_owned(
    OwnedMap owned_map,
    int owned_count,
    int stride,
    const double* position,
    const double* previous,
    double* unwrapped)
{
  const int item = blockIdx.x * blockDim.x + threadIdx.x;
  if (item >= owned_count) {
    return;
  }
  const int atom = owned_map(item);
  for (int axis = 0; axis < 3; ++axis) {
    const int index = axis * stride + atom;
    unwrapped[index] += position[index] - previous[index];
  }
}

template <int kBlockThreads, typename OwnedMap>
__global__ void find_owned_thermo_sums_impl(
    OwnedMap owned_map,
    int owned_count,
    int stride,
    const double* mass,
    const double* potential,
    const double* velocity,
    const double* virial,
    double* thermo)
{
  const int tid = threadIdx.x;
  const int quantity = blockIdx.x;
  const int patches = owned_count == 0 ? 0 : (owned_count - 1) / kBlockThreads + 1;
  __shared__ double values[kBlockThreads];
  double sum = 0.0;
  for (int patch = 0; patch < patches; ++patch) {
    const int item = tid + patch * kBlockThreads;
    if (item >= owned_count) {
      continue;
    }
    const int atom = owned_map(item);
    const double vx = velocity[atom];
    const double vy = velocity[stride + atom];
    const double vz = velocity[2 * stride + atom];
    if (quantity == 0) {
      sum += mass[atom] * (vx * vx + vy * vy + vz * vz);
    } else if (quantity == 1) {
      sum += potential[atom];
    } else {
      const int component = quantity - 2;
      double kinetic = 0.0;
      if (component == 0) kinetic = mass[atom] * vx * vx;
      else if (component == 1) kinetic = mass[atom] * vy * vy;
      else if (component == 2) kinetic = mass[atom] * vz * vz;
      else if (component == 3) kinetic = mass[atom] * vx * vy;
      else if (component == 4) kinetic = mass[atom] * vx * vz;
      else kinetic = mass[atom] * vy * vz;
      sum += virial[component * stride + atom] + kinetic;
    }
  }
  values[tid] = sum;
  __syncthreads();
  for (int offset = blockDim.x >> 1; offset > 0; offset >>= 1) {
    if (tid < offset) {
      values[tid] += values[tid + offset];
    }
    __syncthreads();
  }
  if (tid == 0) {
    thermo[quantity] = values[0];
  }
}

template <typename OwnedMap>
__global__ void scale_owned_velocity_impl(
    OwnedMap owned_map,
    int owned_count,
    int stride,
    double factor,
    double* velocity)
{
  const int item = blockIdx.x * blockDim.x + threadIdx.x;
  if (item >= owned_count) {
    return;
  }
  const int atom = owned_map(item);
  velocity[atom] *= factor;
  velocity[stride + atom] *= factor;
  velocity[2 * stride + atom] *= factor;
}

}  // namespace detail
}  // namespace dmgmd
