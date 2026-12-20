FROM node:24-alpine
WORKDIR /app
COPY package*.json ./
RUN npm ci --omit=dev
COPY engine.js client.js server.cjs index.html ./
ENV HOST=0.0.0.0 PORT=8080
USER node
CMD ["node","server.cjs"]
