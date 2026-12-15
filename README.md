# Blender-FreeCAD Live Link
Live link to send a model from FreeCAD to Blender in a single-click.

![Banner](/banner_live_link.jpg)

This is a fork working on FreeCAD 27.1 and Blender 5.3. It is based on the original work by [Viktor Salai](https://salaivv.com/2023/06/20/live-link-blender) but has been modified to work with the latest versions of FreeCAD and Blender.

1. Support for FreeCAD 27.1. I am running the newest weekly build of 27.1 so that is what I recommend.
2. Separate Export and Sync options.
    - **Export** works like the original addon by creating a body of the currently selected FreeCAD body in Blender.
    - **Sync** is a new operation that also creates a body of the in FreeCAD selected bodies. However it also checks if the body has already been created in Blender. If yes then it simply updates the mesh, position, rotation, material and visibility (depending on what the user selected to synced) to reflect the changes made in FreeCAD. Modifiers and other Blender-specific data is preserved.
3. Support for nested Assemblies.

This project is still in active development and still has significant bugs and limitations. Changes made to the addon may break the link between FreeCAD and Blender. Please report any issues you encounter.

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
2. Place the folder `FreeCADLiveLink` inside the Blender addons directory. Refer to [this page](https://docs.blender.org/manual/en/latest/advanced/blender_directory_layout.html) in the Blender documentation for platform-specific instructions. Then enable the addon from your Preferences.

If you are using the newest weekly build of FreeCAD 27.1 as an AppImage, and Blender 5.3 as a flatpak you can run the `install.sh` script to automatically copy the addon folders to the correct locations.

### Flatpak quirks

During sync the addon creates temporary files in the system temp directory. By default, flatpak applications are not able to access this temp directory. If you are running Blender as a flatpak ensure it has read access to the temp directory:

```sh
flatpak override --user --filesystem=/tmp:ro org.blender.Blender
```

I have not tested with FreeCAD as a flatpak but that will likely require a similar override to ensure it has write access to the temp directory.

## Usage

Once you have installed the scripts, open a model in FreeCAD and also keep Blender running. Click on the `Blender` menu in FreeCAD menu bar and you will see two commands

1. `Export To Blender`: By using this operation the selected model will be exported as an OBJ and imported into your running Blender instance. If done more than once it adds a new body in blender each time. The exported model is not linked to FreeCAD and will not update even if `sync to Blender` is used.

2. `Sync to Blender`: By using this operation the selected model will be exported as an OBJ and imported into your running Blender instance. This function keeps a "link" between the FreeCAD and Blender bodies. If you change the FreeCAD body and use the `Sync to Blender` function again it will update the corresponding model in Blender without overriding modifiers and the like.

Both commands first let the user choose which data to sync. The main section lets you choose mesh, position, rotation, material color and object visibility. If any of these are unchecked, the corresponding data will not be sent to Blender. For mesh this means the Blender model will be an empty object, while for position, rotation, and material color the Blender model will keep its current values. If the model does not exist in Blender, position and rotation will be set to (0, 0, 0) and no material is assigned.

If you want to be able to sync the relative positions of objects in an assembly while still being able to move the assembly in Blender, it is recommended to put the Blender model in an empty parent object. This way the relative positions of the objects in the assembly are preserved and can be synced while still being able to move the assembly as a whole.

Export and Sync both support Bodies as well as Assemblies and Nested Assemblies with linked objects. Note that after the first sync from a new FreeCAD document you will need to save to ensure the document_id and object_id metadata used to sync is saved. Otherwise trying to sync after closing and reopening FreeCAD will break the link.

## Known Issues

Currenly the visibility sync options sometimes does not work as inteded with complex nested assemblies. In one example, if an assembly contains a subassembly as a link and the orginal subassembly is hidden the synced model remains hidden even if the link is visible. As a workaround you can temporarily unhide the original subassembly in FreeCAD before syncing to Blender. Remember it is an option to only sync visibility.