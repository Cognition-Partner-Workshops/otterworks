# The Python feedback handler under the Lambda RIE bundled in the official Python 3.12 base image.
# Build context: services/legacy-portal-lambda.
FROM public.ecr.aws/lambda/python:3.12
COPY feedback/src/handler.py ${LAMBDA_TASK_ROOT}/handler.py
CMD ["handler.handler"]
