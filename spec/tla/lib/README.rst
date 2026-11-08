.. The page of the folder spec/tla/lib in the formal design document
   (listed by spec/tla/README.rst). The document copies this file with external_content
   (doc/specification/formal-design/conf.py).

The helper modules (``spec/tla/lib``)
=====================================

This folder has the modules that the specs use, but that are not part of
the design of the kernel. Today it has one module:

- ``Apalache.tla``: a copy of the standard module ``Apalache`` of the
  Apalache model checker, release 0.62.4, without a change from the
  ``MODULE`` line to the end. TLC needs this copy, because
  ``tla2tools.jar`` has no module ``Apalache``. The header of the file gives
  the source and its hash.
