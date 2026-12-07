# Arm Cortex-A76 Software Optimization Guide

Arm Limited, version 10.0, document PJDOC-466751330-7215.
[Official document](https://documentation-service.arm.com/static/61c1f57d2183326f217720de)

Sections 2.1 and 4.7 distinguish decode, dispatch and issue and describe
the execution pipelines. The guide supports describing the four-wide
decode stage and interpreting it as a reference in the roofline plot.
The observed bottleneck of a specific kernel requires workload evidence.
