docker build -f Dockerfile.apexcam -t model-three-primary-camera .
docker build -f Dockerfile.apexserv -t model-three-primary-server .
docker build -f Dockerfile.apexana -t model-three-primary-analyzer .
docker build -f Dockerfile.apexana -t model-three-proxy-one-analyzer .

docker run -d --name model-three-primary-server -p 6660:6660 --restart unless-stopped model-three-primary-server

docker run -it --name model-three-primary-analyzer -e SERVER="http://10.231.30.38:6660" --restart unless-stopped model-three-primary-analyzer

docker run -it --name model-three-primary-camera -e SERVER="http://10.231.30.38:6660" --device=/dev/video0:/dev/video0 --restart unless-stopped model-three-primary-camera

model-three-proxy-one-analyzer
