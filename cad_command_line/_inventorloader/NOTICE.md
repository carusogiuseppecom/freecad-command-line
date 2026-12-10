# InventorLoader geometry reader

The ACIS reader and STEP geometry conversion are adapted from InventorLoader 1.5.1 by Jens M. Plonka and contributors. The upstream package declares LGPL-3.0-or-later. This directory contains the adapted Python source, the LGPL and GPL v3 texts, and the original upstream LICENSE file. [Upstream source at e94bdf5e](https://github.com/jmplonka/InventorLoader/tree/e94bdf5e29052a0dc7ce6fdf755e956ae507caec)

The FreeCADCommandLine adaptation imports the geometry modules privately, keeps the required binary and numeric helpers, and writes individual shells into temporary STEP files. It handles cone apex vertices, preserves real-number precision, rejects incomplete geometry and cyclic topology, and disables ACIS expression evaluation. Embedded geometry is read locally.
