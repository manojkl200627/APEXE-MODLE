# APEXE
* NOT - a - PROJECT 
* -this-is-to-access-the-element-from-every-node-
* python3 -m pip install fastapi uvicorn psutil requests --break-system-packages


docker build -f Dockerfile.testserver -t primary-test-server .
docker build -f Dockerfile.testserver -t work-proxy-primary-test-server .
docker build -f Dockerfile.testsender -t primary-test-sender .
docker build -f Dockerfile.testsender -t work-proxy-primary-test-sender .


echo "$DISPLAY"
xhost +local:docker
docker run -d   --name primary-sender   --network test-apex-network   -e DISPLAY=$DISPLAY   -v /tmp/.X11-unix:/tmp/.X11-unix:rw   --device=/dev/video0:/dev/video0   --group-add "$(getent group video | cut -d: -f3)"   --restart unless-stopped   primary-sender

docker run -d   --name primary-server   --network test-apex-network   -p 9990:9990   --restart unless-stopped   primary-server

sudo apt update
sudo apt install gnome-terminal