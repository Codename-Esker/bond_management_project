FROM bond_step29-web:latest
WORKDIR /project/backend
COPY --chown=1000:1000 backend/ ./
COPY ai_service/app/manual/guides.json /project/ai_service/app/manual/guides.json
RUN chown 1000:1000 /project/backend
USER 1000:1000
