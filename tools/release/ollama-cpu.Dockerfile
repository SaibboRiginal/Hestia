# The official Ollama for ARM without the NVIDIA libraries: about 25 MB to download instead of 1.8 GB. A Raspberry Pi
# cannot use them, and its installation stood still for 25 minutes. Published as ghcr.io/<owner>/hestia:ollama-cpu by
# .github/workflows/images.yml; install.sh takes the files out of it (ollama_small) and never runs it.
FROM debian:stable-slim AS files
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends curl ca-certificates zstd > /dev/null
RUN set -e; mkdir /out; \
    curl -fsSL --retry 5 -o /tmp/ollama.tar.zst https://ollama.com/download/ollama-linux-arm64.tar.zst; \
    zstd -dc /tmp/ollama.tar.zst | tar -x -C /out --exclude='lib/ollama/cuda*' --exclude='lib/ollama/mlx*'; \
    ls /out/lib/ollama/libggml-cpu-*.so > /dev/null; /out/bin/ollama --version
FROM scratch
COPY --from=files /out /
CMD ["/bin/ollama"]
