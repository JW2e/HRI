VER=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader | head -1)
echo "driver: $VER"
apt-get update && apt-get install -y kmod libglvnd-dev pkg-config vulkan-tools libvulkan1
cd /tmp
[ -f NVIDIA-Linux-x86_64-$VER.run ] || wget -q https://download.nvidia.com/XFree86/Linux-x86_64/$VER/NVIDIA-Linux-x86_64-$VER.run
sh NVIDIA-Linux-x86_64-$VER.run --no-kernel-module --skip-module-load --no-nvidia-modprobe --no-questions --ui=none --no-x-check --no-drm
vulkaninfo --summary 2>&1 | grep -E "deviceName|deviceType"
