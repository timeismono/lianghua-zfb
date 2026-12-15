FROM postgres:16-alpine
RUN apk add --no-cache restic jq
COPY entrypoint.sh /usr/local/bin/pfm-backup
RUN chmod 0755 /usr/local/bin/pfm-backup
USER root
ENTRYPOINT ["/usr/local/bin/pfm-backup"]
CMD ["help"]
