FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ARG API_ORIGIN=http://localhost:28000
# 1 shows a SIMULATION banner (synthetic demo data); the application builds with 0.
ARG SIMULATION=0
ENV VITE_API_ORIGIN=${API_ORIGIN} \
    VITE_SIMULATION=${SIMULATION}
RUN npm run build

FROM nginxinc/nginx-unprivileged:alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
