# Next release

Changes after [LF Nodes 5.5.0](5.5.0.md).

## Changed

- Tone profile and Region measure read each region's black level: `p1`, the
  darkest 1% of its luma, in the profile, on Tone profile's tree and as Region
  measure's "Black (p1)" chart, where the deciles and the shade stand above a
  few crushed pixels.
