# A clean machine, reproducible: Ubuntu 24.04 with nothing but the language.
#   docker build -t gama-l -f docs/Dockerfile .
#   docker run --rm gama-l play
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3-venv ca-certificates \
 && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv /opt/gama && /opt/gama/bin/pip install --no-cache-dir gama-l==2.6.2
ENV PATH=/opt/gama/bin:$PATH
WORKDIR /work
ENTRYPOINT ["gama-l"]
