# Print and assemble the smart hopper

The five build plates produce **43 parts** for one hopper. Plates 1–4 form the body. Plate 5 carries four optical mounts and four scale guides, each made of three pieces.

[Plate layouts and assembly checks (PDF)](assembly.pdf) · [Parts list with STL and STEP paths (CSV)](parts.csv)

## Choose the files

- **Print the complete set.** Open each 3MF as a project in Bambu Studio. Check the part count in the table, select the correct printer and filament, preview the sliced layers and print each plate once. Plate 1 already contains the seven final parts, including the ultrasonic fork.
- **Use another slicer or replace a part.** Import the [STL files](stl/) in millimeters at 100% scale. Each file represents one physical piece. Arrange the parts on your own bed and check their orientation against the PDF. The largest parts are the tray, canopy and bucket.
- **Modify a part.** The [26 STEP models](step/) cover all 43 pieces. Repeated parts share a design. The parts list maps each print to its model. Some STEP files retain their assembly orientation. Use the 3MF layouts for printing.

## Plate settings

We used Bambu PLA Basic on a Bambu Lab H2D with the right 0.4 mm nozzle, textured PEI plate and 0.20 mm layers. Supports were off. The 3MF files contain geometry and project settings. Slice them for your machine.

| 3MF project | Contents | Pieces | PLA | Walls | Infill | Brim |
|---|---|---:|---|---:|---|---|
| [01](01-tray.3mf) | Tray, three saddles, ultrasonic mount | 7 | Black | 3 | 12% gyroid | Auto |
| [02](02-frame.3mf) | Base, electronics carrier, keys | 8 | Black | 3 | 12% gyroid | Auto |
| [03](03-canopy.3mf) | Canopy, cover, rear post | 3 | Black | 3 | 15% gyroid | 10 mm outer |
| [04](04-bucket.3mf) | Single-wall bucket | 1 | White | 2 | 18% grid | Auto |
| [05](05-mounts.3mf) | Optical mounts and scale guides | 24 | White | 3 | 20% gyroid | Off |

We opened all five projects in Bambu Studio and checked the object counts and mesh integrity. All 43 objects passed the manifold check.

## Assembly

Supply the scale, HX711 interface, Arduino Uno, PCA9548A multiplexer, four VL53L0X modules, one HC-SR04 and wiring separately. Keep the electronics disconnected during mechanical assembly.

1. **Fit the frame.** Set P01 on a rigid, level surface. Stack the three P20 keys from bottom to top in order of increasing hole count. Slide P07 fully into the base.
2. **Locate the scale.** Fit each P21 seat around a scale foot and slide P23 toward the center with its curved face inward. Leave about 0.45 mm clearance at each side of the lower disc. Press P24 into place. All scale feet should rest on the bench. [Scale position](views/scale-location.png) · [Guide assembly](views/guide-assembly.png) · [Wedge section](views/wedge-section.png)
3. **Seat the tray.** Set all three P05 saddles at the same height. The arrow on P03 points to the post. Set the bucket on the tray and check that the handle and wires clear the frame and post.
4. **Fit the four optical modules.** Seat each board on P09 with its window facing into the bucket. Align the P16 pins with the board holes and press both ends of the clip. With the bevel up, push P18 from the post toward the inlet. Check that both catches engage. Short F keys go at the inlet (CH2 and CH3), longer notched B keys at the rear (CH4 and CH5). [Plate 5 parts](views/plate-5.png) · [Exploded view](views/optical-mount.png) · [Clip section](views/clip-section.png) · [Keys](views/locking-keys.png)
5. **Close the canopy.** Fit the center HC-SR04 with P10, P17 and P18_Fork_HC. Slide P08 onto the post, insert P14 and fit P19. Check that the canopy has no contact with the weighed parts.
6. **Check the load path.** Connect the electronics using the hardware guide at the repository root. Tare the empty hopper. Apply a known mass, remove it and verify that the display returns to zero.

## Assembly references

| Revision | Role | FreeCAD | STEP |
|---|---|---|---|
| R13 | Frame, tray, hopper and canopy interfaces | [Body](cad/Hopper_R13.FCStd) | [Assembly](cad/Hopper_R13_Assembly.step) |
| R16 | Four guides around the scale | [Guides](cad/R16_Continuous.FCStd) | [Assembly](cad/R16_Continuous.step) |
| R19 | Revised mounts for the optical boards | [Mounts](cad/R19_IR.FCStd) | [Assembly](cad/R19_IR_Check.step) |

The R13 assembly still shows the earlier optical hardware and illustrative wiring. Use the R19 mount files on plate 5 and the channel assignments in the hardware guide. The R19 assembly shows the clip under compression. Print the free shape in the supplied STL or 3MF. Its design file is [P16_Clip_Free.step](step/P16_Clip_Free.step).

[Body rendering](views/hopper.png) · [Bench prototype](views/bench.jpg)
