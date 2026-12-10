"""Binary and numeric helpers from InventorLoader (Jens M. Plonka)."""

import datetime, sys, re, os
from struct import Struct, unpack_from, pack
from FreeCAD import Vector as VEC, Console
from .importerConstants import ENCODING_FS, CENTER

def logInfo(msg, *args):
    pass

logAlways = logInfo

def logWarning(msg, *args):
    Console.PrintLog((msg % args if args else str(msg)) + "\n")

logError = logWarning

def getColorDefault():
    return None

def getColor(name):
    return None

UINT8      = Struct('<B').unpack_from

UINT16     = Struct('<H').unpack_from

SINT16     = Struct('<h').unpack_from

UINT32     = Struct('<L').unpack_from

UINT64     = Struct('<Q').unpack_from

SINT32     = Struct('<l').unpack_from

SINT64     = Struct('<q').unpack_from

FLOAT32    = Struct('<f').unpack_from

FLOAT64    = Struct('<d').unpack_from

def getBoolean(data, offset):
	'''
	Returns a single boolean value.
	Args:
		data
			A binary string.
		offset
			The zero based offset of the boolean value.
	Returns:
		True if the byte at the offset is '1', False if it is '0'
		Otherwise an exception will be thrown.
	'''
	val, = UINT8(data, offset)
	if (val == 1): return True, offset + 1
	if (val == 0): return False, offset + 1
	raise ValueError(u"Expected either 0 or 1 but found %02X" %(val))

def getUInt8(data, offset):
	'''
	Returns a single unsingned 8-Bit value (byte).
	Args:
		data
			A binary string.
		offset
			The zero based offset of the byte.
	Returns:
		The unsigned 8-Bit value at offset.
		The new position in the 'stream'.
	'''
	val, = UINT8(data, offset)
	return val, offset + 1

def getUInt16(data, offset):
	'''
	Returns a single unsingned 16-Bit value.
	Args:
		data
			A binary string.
		offset
			The zero based offset of the unsigned 16-Bit value.
	Returns:
		The unsigned 16-Bit value at offset.
		The new position in the 'stream'.
	'''
	val, = UINT16(data, offset)
	return val, offset + 2

def getSInt16(data, offset):
	'''
	Returns a single signed 16-Bit value.
	Args:
		data
			A binary string.
		offset
			The zero based offset of the signed 16-Bit value.
	Returns:
		The signed 16-Bit value at offset.
		The new position in the 'stream'.
	'''
	val, = SINT16(data, offset)
	return val, offset + 2

def getUInt32(data, offset):
	'''
	Returns a single unsingned 32-Bit value.
	Args:
		data
			A binary string.
		offset
			The zero based offset of the unsigned 32-Bit value.
	Returns:
		The unsigned 32-Bit value at offset.
		The new position in the 'stream'.
	'''
	val, = UINT32(data, offset)
	return val, offset + 4

def getUInt64(data, offset):
	'''
	Returns a single unsingned 64-Bit value.
	Args:
		data
			A binary string.
		offset
			The zero based offset of the unsigned 64-Bit value.
	Returns:
		The unsigned 64-Bit value at offset.
		The new position in the 'stream'.
	'''
	val, = UINT64(data, offset)
	return val, offset + 8

def getSInt32(data, offset):
	'''
	Returns a single signed 32-Bit value.
	Args:
		data
			A binary string.
		offset
			The zero based offset of the signed 32-Bit value.
	Returns:
		The signed 32-Bit value at offset.
		The new position in the 'stream'.
	'''
	val, = SINT32(data, offset)
	return val, offset + 4

def getSInt64(data, offset):
	'''
	Returns a single signed 64-Bit value.
	Args:
		data
			A binary string.
		offset
			The zero based offset of the signed 32-Bit value.
	Returns:
		The signed 32-Bit value at offset.
		The new position in the 'stream'.
	'''
	val, = SINT64(data, offset)
	return val, offset + 8

def getFloat32(data, offset):
	'''
	Returns a double precision float value from a single one.
	Args:
		data
			A binary string.
		offset
			The zero based offset of the array.
	Returns:
		The double precision float value at offset from a single one.
		The new position in the 'stream'.
	'''
	val, = FLOAT32(data, offset)
	val = float(val)
	return val, offset + 4

def getFloat64(data, offset):
	'''
	Returns a double precision float value.
	Args:
		data
			A binary string.
		offset
			The zero based offset of the array.
	Returns:
		The double precision float value at offset.
		The new position in the 'stream'.
	'''
	val, = FLOAT64(data, offset)
	return val, offset + 8

def getFloat64A(data, offset, size):
	'''
	Returns an array of double precision float values.
	Args:
		data
			A binary string.
		offset
			The zero based offset of the array.
		size
			The size of the array.
	Returns:
		The array of double precision float values at offset.
		The new position in the 'stream'.
	'''
	val = unpack_from('<' + 'd'*int(size), data, offset)
	return val, int(offset + 8 * size)

def isEqual(a, b, e = 0.0001):
	if (a is None): return isEqual(b, CENTER)
	if (b is None): return isEqual(a, CENTER)
	return ((a - b).Length < e)

def isEqual1D(a, b, e = 0.0001):
	if (a is None): return isEqual1D(b, 0.0)
	if (b is None): return isEqual1D(a, 0.0)
	return abs(a - b) < e

def isString(value):
	if (type(value) is str): return True
	if (sys.version_info.major < 3) and (type(value) is unicode):
		return True
	return False

def reshape(nums, size):
	if size == 1: return nums
	return [[nums[size * i + j] for j in range(size)] for i in range(len(nums) // size)]
