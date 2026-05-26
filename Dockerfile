FROM ghcr.io/prefix-dev/pixi:0.69.0 AS build

WORKDIR /app

COPY pixi.toml pixi.lock ./
COPY app ./app
COPY README.md ./

RUN pixi install --locked -e prod

RUN pixi shell-hook -e prod -s bash > /shell-hook
RUN echo '#!/bin/bash' > /app/entrypoint.sh
RUN cat /shell-hook >> /app/entrypoint.sh
RUN echo 'exec "$@"' >> /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh


FROM ubuntu:24.04 AS production

WORKDIR /app

COPY --from=build /app/.pixi/envs/prod /app/.pixi/envs/prod
COPY --from=build /app/entrypoint.sh /app/entrypoint.sh
COPY --from=build /app/app /app/app

EXPOSE 8000

ENTRYPOINT ["/app/entrypoint.sh"]

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
