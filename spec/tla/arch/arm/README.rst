.. The page of the folder spec/tla/arch/arm in the formal design document
   (listed by arch/README.rst). The document copies this
   file with external_content (doc/specification/formal-design/conf.py).

Arm Cortex-M (``spec/tla/arch/arm``)
====================================

The module ``CortexM`` is the world below the scheduler. It is an assumption
module: it states only what ``kernel/sched.c`` relies on. Each item that
rests on the architecture code or on a document has the tag ``@assumption``
with that location. It has the CPUs, the ISRs and their CPUs, the outer
interrupt lock (``irq_lock()`` outside a kernel call) and the two variants
of the context switch on Cortex-M: ``CONFIG_USE_SWITCH`` (the switch is in
the step of the reschedule point) and ``arch_swap()`` with PendSV (the step
PendSV selects later, and ISRs can run in the gap).

.. tla:module:: CortexM
   :body:
   :property-needs:
