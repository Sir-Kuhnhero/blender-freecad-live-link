import bpy
from bpy.app.handlers import persistent
import socket
import threading
import time
import json
import uuid
from dataclasses import dataclass

@dataclass
class objectClass:
    name: str = None
    label: str = None
    position: list = None
    rotation: list = None
    mesh: str = None
    material: list = None
    visible: bool = None
    document_id: str = None
    instance_id: str = None

@dataclass
class objectTreeClass:
    object: objectClass
    children: list['objectTreeClass']

@dataclass
class importedObject:
    name: str = None
    label: str = None
    import_object = None

class importCall:
    path = None
    method = None
    trees: list[objectTreeClass] = None 
    objects: list[importedObject] ## Soon to be deprictated
    options = None
    status = None
    error_message = None


bl_info = {
    "name": "FreeCAD Live Link",
    "description": "Live link for FreeCAD",
    "author": "Salai Vedha Viradhan",
    "version": (0, 1, 0),
    "blender": (2, 80, 0),
    "category": "Import-Export"
}


import_call = importCall()


class SyncIdentityError(Exception):
    pass


def _is_uuid(value):
    if not isinstance(value, str) or not value:
        return False
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


def _require_identity(obj):
    '''Ensure required identity properties are valid'''
    label = obj.label or obj.name or "unknown object"
    if not _is_uuid(obj.document_id):
        raise SyncIdentityError(
            f"Malformed FreeCAD document ID for {label}: {obj.document_id!r}"
        )
    for segment in obj.instance_id.split("/"):
        if not _is_uuid(segment):
            raise SyncIdentityError(
                f"Malformed FreeCAD instance ID for {label}: {obj.instance_id!r}"
            )


def find_objects_by_identity(document_id, instance_id, ignore_non_sync=False):
    '''Find all Blender objects with the given FreeCAD document and instance IDs.'''
    matches = []
    for obj in bpy.data.objects:
        if (
            obj.get("freecad_document_id") == document_id
            and obj.get("freecad_instance_id") == instance_id
        ):
            if ignore_non_sync and obj.get("sync") is not True:
                continue
            
            matches.append(obj)
    return matches


def set_link_properties(bl_obj, obj, sync=False):
    bl_obj["freecad_document_id"] = obj.document_id or ""
    bl_obj["freecad_instance_id"] = obj.instance_id or ""
    bl_obj["freecad_label"] = obj.label or ""
    bl_obj["sync"] = bool(sync)


def _set_material_color(bl_obj, color):
    if not color or bl_obj.data is None:
        return
    if len(color) not in (3, 4):
        raise ValueError(f"Expected an RGB or RGBA material color, got {color!r}")

    rgb = tuple(float(component) for component in color[:3])
    alpha = float(color[3]) if len(color) == 4 else 1.0
    rgba = rgb + (alpha,)

    if bl_obj.data.users > 1:
        bl_obj.data = bl_obj.data.copy()

    # get materials or create a new one if none exist
    mesh_materials = bl_obj.data.materials
    if not mesh_materials:
        mesh_materials.append(
            bpy.data.materials.new(name=f"{bl_obj.name} Material")
        )

    material = mesh_materials[0]
    if material.users > 1:
        material = material.copy()
        mesh_materials[0] = material

    # Update the first material's BSDF color and ensure it's unique to this object
    # material.diffuse_color = rgba # <-- this sets the viewport color. Might be an optional toggle later.
    if material.use_nodes and material.node_tree:
        shader = material.node_tree.nodes.get("Principled BSDF")
        base_color = shader.inputs.get("Base Color") if shader else None
        if base_color:
            base_color.default_value = rgba


def _update_existing_object_mesh(existing_obj, imported_obj):
    '''Updates the mesh of an existing Blender object with the imported mesh, preserving materials.'''
    new_mesh = imported_obj.data

    if new_mesh is not None:
        old_mesh = existing_obj.data
        old_materials = [slot.material for slot in existing_obj.material_slots]

        existing_obj.data = new_mesh

        if old_materials:
            for i, material in enumerate(old_materials):
                if i < len(existing_obj.material_slots):
                    existing_obj.material_slots[i].material = material
                else:
                    existing_obj.data.materials.append(material)

        if old_mesh is not None and old_mesh.users == 0:
            bpy.data.meshes.remove(old_mesh)

    bpy.data.objects.remove(imported_obj, do_unlink=True)

def import_objectTree(tree: objectTreeClass, parent=None):
    obj_context = tree.object
    existing_obj = None

    if import_call.method == "sync":
        _require_identity(obj_context)

        matches = find_objects_by_identity(obj_context.document_id, obj_context.instance_id, ignore_non_sync=True)
        
        if len(matches) > 1:
            raise SyncIdentityError(
                f"Ambiguous Blender sync identity for document {obj_context.document_id}, "
                f"instance {obj_context.instance_id}: "
                f"{', '.join(sorted(m.name for m in matches))}"
            )

        if matches:
            existing_obj = matches[0]
        else:
            existing_obj = None

    elif import_call.method == "export":
        if obj_context.document_id or obj_context.instance_id:
            _require_identity(obj_context)

    # Create a new Blender object for the imported FreeCAD object
    if obj_context.mesh == None:
        # No mesh to import, create an empty object with sphere display
        bl_obj = bpy.data.objects.new(obj_context.label or "Empty", None)
        bl_obj.empty_display_type = 'SPHERE'
        bpy.context.collection.objects.link(bl_obj)
    else:
        # import mesh from tree.mesh using Blender 4.0+ operator
        bpy.ops.wm.obj_import(filepath=obj_context.mesh, forward_axis='Y', up_axis='Z')
        bl_obj = bpy.context.selected_objects[0]

    if parent:
        bl_obj.parent = parent
    else:
        # Apply scale to parent objects (FreeCAD uses mm, Blender uses m)
        bl_obj.scale = (0.001, 0.001, 0.001)

    # Determine which object to use for parenting children
    final_obj = None

    # Handle the import method (sync or export) and set properties accordingly
    if import_call.method == "sync":
        if existing_obj is not None:
            _update_existing_object_mesh(existing_obj, bl_obj)
            set_link_properties(existing_obj, obj_context, sync=True)
            final_obj = existing_obj
        else:
            bl_obj.name = obj_context.label or "SyncedObject"
            set_link_properties(bl_obj, obj_context, sync=True)
            final_obj = bl_obj
    elif import_call.method == "export":
        bl_obj.name = obj_context.label or "ExportedObject"
        set_link_properties(bl_obj, obj_context, sync=False)
        final_obj = bl_obj

    # Set / update object Rotation, position and material color

    if obj_context.rotation is not None:
        final_obj.rotation_mode = 'QUATERNION'
        # Freecad uses (x, y, z, w) and Blender uses (w, x, y, z)
        final_obj.rotation_quaternion = (obj_context.rotation[3], obj_context.rotation[0], obj_context.rotation[1], obj_context.rotation[2])

    if obj_context.position is not None:
        final_obj.location = (obj_context.position[0], obj_context.position[1], obj_context.position[2])

    _set_material_color(final_obj, obj_context.material)

    final_obj.hide_set(obj_context.visible == False)
    final_obj.hide_render = obj_context.visible == False

    for child in tree.children:
        import_objectTree(child, parent=final_obj)

def obj_data_monitor():
    global import_call

    if import_call.path != None:
        try:
            for tree in import_call.trees:
                import_objectTree(tree)
            import_call.path = None
            import_call.trees = None
            import_call.options = None
            import_call.error_message = None
            import_call.status = 'SUCCESS'
        except Exception as e:
            print(f"Import error: {e}")
            import_call.path = None
            import_call.trees = None
            import_call.error_message = str(e)
            import_call.status = 'FAILURE'
    return 1.0

def create_objectTree_from_dict(data) -> objectTreeClass:
    obj_data = data.get("object", {})
    obj = objectClass(
        name=obj_data.get("name"),
        label=obj_data.get("label"),
        position=obj_data.get("position"),
        rotation=obj_data.get("rotation"),
        mesh=obj_data.get("mesh_path"),
        material=obj_data.get("material"),
        visible=obj_data.get("visible"),
        document_id=obj_data.get("document_id"),
        instance_id=obj_data.get("instance_id"),
    )

    children_data = data.get("children", [])
    children = [create_objectTree_from_dict(child) for child in children_data]

    return objectTreeClass(object=obj, children=children)

def receive_data():

    global import_call

    server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_address = ('localhost', 25000)
    
    try:
        server_socket.bind(server_address)
    except OSError as e:
        print(f"Failed to bind socket: {e}. Port may already be in use.")
        return

    while True:
        server_socket.listen(5)
        print("Listening for OBJs...")

        connection, client_address = server_socket.accept()
        print("Connected with FreeCAD instance:", client_address)

        # Receive data in chunks until complete
        data_chunks = []
        while True:
            chunk = connection.recv(4096)
            if not chunk:
                break
            data_chunks.append(chunk)
            # Check if we received a complete JSON message
            try:
                json.loads(b''.join(data_chunks).decode())
                break  # Valid JSON received, stop reading
            except json.JSONDecodeError:
                continue  # Incomplete JSON, keep reading
        
        data = b''.join(data_chunks).decode()
        print(f"Received {len(data)} bytes from FreeCAD")

        # Parse the JSON data
        try:
            message_data = json.loads(data)
            method = message_data.get("method")
            import_call.path = message_data.get("path")
            import_call.options = message_data.get("options") or {}
            import_call.error_message = None
            objects_data = message_data.get("objects", [])

            if method == "sync" or method == "export":
                import_call.method = method
                import_call.trees = []
                for obj_tree in objects_data:
                    import_call.trees.append(create_objectTree_from_dict(obj_tree))
            else:
                import_call.method = None
                import_call.trees = []
        except json.JSONDecodeError as e:
            print(f"JSON decode error: {e}")
            raise ValueError("Invalid JSON format received")

        import_call.status = 'IMPORTING'

        while import_call.status != None:
            if import_call.status == 'SUCCESS':
                connection.sendall("Successfully imported OBJ!".encode())
                break
            elif import_call.status == 'FAILURE':
                error_message = import_call.error_message or "Failed imported OBJ."
                connection.sendall(error_message[:1024].encode())
                break
            else:
                time.sleep(3)
                continue

        import_call.status = None
        connection.close()

def cleanup_threads():
    threads_cleaned = False
    while not threads_cleaned:
        time.sleep(2)
        for thread in threading.enumerate():
            if thread.getName() == "MainThread" and thread.is_alive() == False:
                try:
                    cleanup_socket = socket.socket()
                    cleanup_socket.connect(('localhost', 25000))
                    cleanup_socket.send(b"Quit Blender!")
                    cleanup_socket.close()
                except (ConnectionRefusedError, OSError) as e:
                    print(f"Cleanup connection failed: {e}")
                threads_cleaned = True
                break

@persistent
def start_live_link(scene):
    threading.Thread(target=receive_data, args=()).start()
    threading.Thread(target=cleanup_threads, args=()).start()
    bpy.app.timers.register(obj_data_monitor)

def register():
    bpy.app.handlers.load_post.append(start_live_link)

def unregister():
    bpy.app.handlers.load_post.remove(start_live_link)