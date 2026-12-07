# Easy 3D Repair

Fixes the "thousands of errors" slicers report on 3D-print models, in bulk. Runs on your computer. Nothing is uploaded.

![Easy 3D Repair after repairing a model](docs/screenshot.png)

## What it does

- Fills holes and fixes flipped faces
- Removes duplicate faces and tiny floating specks
- Repairs many files in one go
- Reads STL, 3MF, OBJ, PLY, STEP, FBX, glTF and more. Output is always STL
- Never changes your originals

## How to use

- Double-click **Start Easy 3D Repair.command** (or run `./run.sh`). First launch takes about a minute to set up.
- Your browser opens at http://127.0.0.1:8765
- Drop your 3D files onto the box, or click it to choose them
- Optional: open **Options** to skip big holes or keep tiny parts
- Wait for **Watertight ✓** on each file
- Click **Download all** to save the fixed files
- Copies are also kept in the `fixed` folder

![The Options panel](docs/screenshot-options.png)

## Good to know

- Needs Python 3. The double-click launcher is for Mac; elsewhere run `./run.sh`
- Best for small defects. It doesn't fix self-intersections or thin walls
- Full details, file-format notes and limits: [docs/DETAILS.md](docs/DETAILS.md)

## License

Apache 2.0 with the [Commons Clause](https://commonsclause.com/) v1.0. See [LICENSE](LICENSE).

- Free to download, use, modify and contribute via pull requests
- You may not sell it, including charging for hosting or for support/consulting based on it
- Source-available, not OSI-approved open source

## Next step

Once your models are repaired, try [easy3d-key](https://github.com/DougieDJ/easy3d-key).
