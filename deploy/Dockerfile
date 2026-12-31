# syntax=docker/dockerfile:1
# Multi-stage build of the Rust platform (service, load generator, MQTT broker) and the Svelte dashboard.
#   docker build -f deploy/Dockerfile -t rac-platform .
FROM node:22-slim AS dash
WORKDIR /app/dashboard
COPY dashboard/package.json ./
RUN npm install --no-audit --no-fund
COPY dashboard/ ./
RUN npm run build

FROM rust:1-slim AS rust
WORKDIR /app
COPY rust/ ./rust/
RUN cd rust && cargo build --release -p rac-server -p rac-loadgen -p rac-broker

FROM debian:bookworm-slim
RUN useradd -m rac
WORKDIR /app
COPY --from=rust /app/rust/target/release/rac-server /app/rust/target/release/rac-loadgen /app/rust/target/release/rac-broker /usr/local/bin/
COPY --from=dash /app/dashboard/dist /app/dashboard/dist
COPY models/export.json /app/models/export.json
COPY data/synthetic/test.csv /app/data/synthetic/test.csv
COPY results /app/results
USER rac
EXPOSE 8080
CMD ["rac-server", "--model", "/app/models/export.json", "--bind", "0.0.0.0:8080", "--demo", "--static-dir", "/app/dashboard/dist", "--results-dir", "/app/results"]
