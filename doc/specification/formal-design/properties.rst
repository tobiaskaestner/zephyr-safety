Model Properties
================

The model has two parts. The operators are the behavior part: they
follow the C code, also where the code is surprising. The properties with a
``@source`` tag are the property part: each one states a requirement or a
documented rule, written from that source and not from the code. A property
of the property part that fails on the model is a design finding. Its
run in the ``mc.yaml`` of the model expects the failure and names the
finding.

Each property with an ``@expresses`` or ``@source`` tag, or with the kind
``invariant``, ``action-property``, ``liveness`` or ``probe``, is a need of
the type "Model Property". A requirement that a property expresses or comes
from lists the property as "Expressed by". The column "Source" gives the
``@source`` tags.

.. needtable::
   :types: prop
   :columns: id, title, kind, expected, tla_source as "Source", tla_module as "Module"
   :style: table
