# Blender-FreeCAD Live Link
Live link to send a model from FreeCAD to Blender in a single-click.

Final source code of my article [Build your own Live Links for Blender (and more)](https://salaivv.com/2023/06/20/live-link-blender).

![Banner](/banner_live_link.jpg)

## How it works

The Blender addon creates a listening socket as soon as Blender starts up. FreeCAD exports mesh files to a temporary directory and sends Blender a JSON message containing the mesh paths, object hierarchy, transforms, and sync identity.

```mermaid
flowchart LR
    A["FreeCAD creates/reuses UUIDs<br/>exports mesh"] -->|"JSON + IDs + mesh path"| B["Blender"]
    B --> C{"Action"}
    C -->|"Export"| D["Import new object"]
    C -->|"Sync"| E["Find by document_id + instance_id"]
    E -->|"Match"| F["Update mesh"]
    E -->|"No match"| G["Create synced object"]
    D --> H["Reply; FreeCAD cleans up"]
    F --> H
    G --> H
```

## Installation

1. Place the folder `BlenderLiveLink` inside the Mod directory of FreeCAD installation folder. Refer to [this page](https://wiki.freecad.org/Installing_more_workbenches) in the FreeCAD wiki for platform-specific instructions.
2. Place the folder `FreeCADLiveLink` inside the Blender addons directory. Refer to [this page](https://docs.blender.org/manual/en/latest/advanced/blender_directory_layout.html) in the Blender documentation for platform-specific instructions. Then enable the addon from the your Preferences.

### Flatpak quirks

During sync the addon creates temporary files in the system temp directory. By default, flatpak applications are not able to access this temp directory. If you are running Blender as a flatpak ensure it has read access to the temp directory:

```sh
flatpak override --user --filesystem=/tmp:ro org.blender.Blender
```

I have not tested with FreeCAD as a flatpak but that will likely require a simmilar override to ensure it has write access to the temp directory.

## Usage

Once you have installed the scripts, open a model in FreeCAD and also keep Blender running. Click on the `Blender` menu in FreeCAD menu bar and you will see two commands

1. `Export To Blender`: By using this operation the selected model will be exported as an OBJ and imported into your running Blender instance. If done more than once it adds a new body in blender each time.

2. `Sync to Blender`: By using this operation the selected model will be exported as an OBJ and imported into your running Blender Instance. This function keeps a "link" between the FreeCAD and Blender bodies. If you change the FreeCAD body and use the `Sync to Blender` function again it will update the corresponing mesh in Blender without overriding colours or modifyers. It however will override scalling, position and rotation changes. it is recomended to use a empty body to containe the synced body in order to be able to move, rotate and scale it.

Both these command support Bodies as well as Assemblies and Nested Assemblies with liked objetcs. Note that after the first sync from a new FreeCAD document you will need to save to ensure the document_id used to sync is saved. Otherwise trying to sync after closing and reopening FreeCAD will break the link.

## Notes

This is a forke with the following improvements (WIP)

1. Support for FreeCAD 27.1. I am runnign the newest weekly build of 27.1 so that is what I recomend.
2. Seperate Export and Sync options.
    - Export works like the original addon by creating a body of the currently selected FreeCAD body in blender
    - Sync is a new operation that also creates a bodie of the in FreeCAD selected bodies. However it also checks if the body have already been created in blender. If yes then it simply updates the mesh to reflect the changes made in FreeCAD. It does not chage Position, Modifyers and material.  
3. Support for nested Assenblies

This project is still in active development and still has significant bugs and limitations.