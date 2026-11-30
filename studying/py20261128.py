import numpy as np

arr = np.arange(12)
arr.resize(3,4)
print(arr)
print(arr[1,2])
print(arr[1:3,1:3])
arr1 = np.arange(1,31,2)
print(arr1)
print(arr1.size)
arr2 = arr1.reshape(3,5)
print(arr2)
arr2_t = arr2.T
print(arr2_t)
arr2_flat = arr2_t.flatten()
print(arr2_flat)
print(arr2_t.ndim)