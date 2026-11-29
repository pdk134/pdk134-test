import numpy as np
import copy

a = np.arange(18)
print(a)
arr_2d = a.reshape(6,3)
print(arr_2d)
arr_t = arr_2d.T
print(arr_t)
arr_resized = np.resize(arr_t, (6,4))
print(arr_resized)
b = arr_resized.copy()
print(b)
b.resize(7,4,refcheck=False)
print(b)