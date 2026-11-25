FROM node:22.14.0-alpine3.21

RUN addgroup -S -g 10001 atmos && adduser -S -u 10001 -G atmos atmos
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY --chown=atmos:atmos . .
USER atmos
EXPOSE 5173
CMD ["npm", "run", "dev"]

