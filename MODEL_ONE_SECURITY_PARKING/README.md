# APEXE
* NOT - a - PROJECT 
* -this-is-to-access-the-element-from-every-node-
* python3 -m pip install fastapi uvicorn psutil requests --break-system-packages


docker build -f Dockerfile.cameraseed -t model-one-primary-camera .
docker build -f Dockerfile.testserver -t work-proxy-primary-test-server .
docker build -f Dockerfile.testsender -t primary-test-sender .
docker build -f Dockerfile.testsender -t work-proxy-primary-test-sender .


echo "$DISPLAY"
xhost +local:docker
docker run -d   --name primary-sender   --network test-apex-network   -e DISPLAY=$DISPLAY   -v /tmp/.X11-unix:/tmp/.X11-unix:rw   --device=/dev/video0:/dev/video0   --group-add "$(getent group video | cut -d: -f3)"   --restart unless-stopped   primary-sender

docker run -d   --name primary-server   --network test-apex-network   -p 9990:9990   --restart unless-stopped   primary-server

sudo apt update
sudo apt install gnome-terminal







docker run -it --device=/dev/video0:/dev/video0 -e SERVER="http://<YOUR_SERVER_IP>:8880" camera-seed


docker run -it   --name model-one-primary-camera --device=/dev/video0:/dev/video0  --restart unless-stopped  model-one-primary-camera

docker run -it --name model-one-analyzer -e SERVER="http://<YOUR_SERVER_IP>:8880" -v $(pwd)/snapshots:/app/snapshots --restart unless-stopped model-one-analyzer

docker build -f Dockerfile.analyzerModel1 -t model-one-primary-analyzer .

docker run -d \
  --name model-one-server \
  -p 8880:8880 \
  --restart unless-stopped \
  model-one-server