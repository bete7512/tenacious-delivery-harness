FROM mirror.gcr.io/library/python:3.12-slim
WORKDIR /harness
COPY sandbox/wheels/ /tmp/wheels/
RUN pip install --no-index --no-cache-dir /tmp/wheels/*.whl && rm -rf /tmp/wheels
COPY mcpc.py ./
COPY apps/common.py apps/
COPY apps/template/ apps/template/
COPY checks/run_checks.py checks/mutants.py checks/SEALED.sha256 checks/
COPY tools/seal_checks.py tools/
COPY sandbox/serve.py sandbox/factory.py sandbox/
ENV PORT=8080 PYTHONUNBUFFERED=1
EXPOSE 8080
ENTRYPOINT ["python3", "/harness/sandbox/serve.py"]
