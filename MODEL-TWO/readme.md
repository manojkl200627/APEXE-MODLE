docker build -f Dockerfile.serv -t model-two-primary-server .

docker run -d --name model-two-primary-server -p 7770:7770 --restart unless-stopped model-two-primary-server

docker run -it --name model-two-primary-analyzer -e SERVER="http://10.231.30.38:7770" --restart unless-stopped model-two-primary-analyzer

docker run -it --name model-two-primary-camera -e SERVER="http://10.231.30.38:7770" --device=/dev/video0:/dev/video0 --restart unless-stopped model-two-primary-camera

model-two-proxy-one-analyzer
