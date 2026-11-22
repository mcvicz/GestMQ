# GestMQ: development on the laptop, deployment to the Raspberry Pi over SSH.

# SSH host of the Pi (alias in ~/.ssh/config, or user@gestmq.local)
PI ?= gestmq
# Broker address seen from the laptop
BROKER ?= gestmq.local
# Staging directory in the Pi user's home
SRC ?= gestmq-src
MODEL_URL = https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task
MOSQUITTO ?= $(shell command -v mosquitto || echo /opt/homebrew/opt/mosquitto/sbin/mosquitto)

.PHONY: setup test model dev-broker dev-detector dev-mapper dev-laptop fake watch \
        deploy ap status logs

setup:
	uv sync --extra detector --extra laptop

test:
	uv run pytest -q

model: models/gesture_recognizer.task

models/gesture_recognizer.task:
	mkdir -p models
	curl -fsSL -o $@ $(MODEL_URL)

# --- local development (each in its own terminal) ---
dev-broker:
	$(MOSQUITTO) -c deploy/mosquitto/dev.conf -v

dev-detector: model
	GESTMQ_PREVIEW=1 uv run python -m gestmq.detector

dev-mapper:
	uv run python -m gestmq.mapper

dev-laptop:
	uv run python -m gestmq.clients.laptop --host localhost

fake:
	uv run python -m gestmq.tools.fake_detector --host localhost

watch:
	mosquitto_sub -h $(BROKER) -v -t 'gestmq/#'

# --- Raspberry Pi ---
deploy:
	rsync -az --delete --exclude .venv --exclude .git --exclude models \
	  --exclude __pycache__ --exclude .pytest_cache ./ $(PI):$(SRC)/
	ssh $(PI) 'sudo bash $(SRC)/deploy/install.sh $(SRC)'

ap:
	ssh $(PI) 'sudo bash $(SRC)/deploy/network/setup-ap.sh'

status:
	ssh $(PI) 'systemctl --no-pager status gestmq.target gestmq-detector gestmq-mapper mosquitto'

logs:
	ssh $(PI) 'journalctl -f -u gestmq-detector -u gestmq-mapper -u mosquitto'
