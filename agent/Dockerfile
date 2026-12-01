# Image de l'agent hybride : Python + scikit-learn + client Kubernetes officiel.
FROM python:3.14-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY agent_hybride/ agent_hybride/
COPY modele/ modele/
USER 1000:1000
ENTRYPOINT ["python", "-m", "agent_hybride"]
