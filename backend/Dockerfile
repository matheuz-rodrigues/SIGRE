FROM python:3.12.15-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
	PYTHONUNBUFFERED=1

WORKDIR /app

# upgrade: a imagem base é fixada por versão; as correções de segurança do Debian entram a cada build
RUN apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends \
	build-essential \
	&& rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/requirements.txt
# O pip sai da imagem depois de instalar as dependências: a API não usa pip em execução, e o pip
# vendoriza o pkg_resources do setuptools 70.3.0 (CVE-2025-47273 no SBOM dele)
RUN pip install --no-cache-dir --upgrade pip "setuptools>=78.1.1" && \
	pip install --no-cache-dir -r /app/requirements.txt && \
	pip uninstall -y pip

COPY . /app

RUN chmod +x /app/scripts/init.sh \
	&& addgroup --system app && adduser --system --group app \
	&& chown -R app:app /app

USER app

EXPOSE 8000

CMD ["/app/scripts/init.sh"]
