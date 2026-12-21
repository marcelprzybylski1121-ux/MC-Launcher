import minecraft_launcher_lib as mll

for version in ["26.2", "1.21.4", "1.16.1"]:
    print(version, "supported by Fabric:", mll.fabric.is_minecraft_version_supported(version))

print("Latest Fabric loader:", mll.fabric.get_latest_loader_version())