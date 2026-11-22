# GestMQ: development on the laptop, deployment to the Raspberry Pi over SSH.
#   make deploy    one command: copy, install, start everything on the Pi
#   make laptop    run the laptop client against the Pi

# SSH host of the Pi (alias in ~/.ssh/config, or user@gestmq.local)
PI ?= gestmq
# Broker address seen from the laptop (AP mode: 10.42.0.1)
BROKER ?= gestmq.local
# Staging directory in the Pi user's home
SRC ?= gestmq-src
# Password of the Pi's Wi-Fi (make ap)
AP_PASSWORD ?= gestmq-demo
MODEL_URL = https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task
MOSQUITTO ?= $(shell command -v mosquitto || echo /opt/homebrew/opt/mosquitto/sbin/mosquitto)

.PHONY: setup test model requirements dev-broker dev-detector dev-mapper dev-laptop \
        dev-dashboard fake watch deploy laptop dashboard ap status logs

setup:
	uv sync --extra detector --extra laptop

test:
	uv run pytest -q

model: models/gesture_recognizer.task

models/gesture_recognizer.task:
	mkdir -p models
	curl -fsSL -o $@ $(MODEL_URL)

# pinned, hash-checked dependencies for pip on the Pi, generated from uv.lock
requirements:
	uv export --frozen --no-dev --extra detector --no-emit-project -q -o deploy/requirements-pi.txt

# --- local development (each in its own terminal) ---
dev-broker:
	$(MOSQUITTO) -c deploy/mosquitto/dev.conf -v

dev-detector: model
	GESTMQ_PREVIEW=1 uv run python -m gestmq.detector

dev-mapper:
	uv run python -m gestmq.mapper

dev-laptop:
	uv run python -m gestmq.clients.laptop --host localhost

dev-dashboard:
	@echo "http://localhost:8080"
	python3 -m http.server 8080 --bind 127.0.0.1 --directory dashboard

fake:
	uv run python -m gestmq.tools.fake_detector --host localhost

watch:
	mosquitto_sub -h $(BROKER) -v -t 'gestmq/#'

# --- Raspberry Pi ---
deploy: requirements
	rsync -az --delete --exclude .venv --exclude .git --exclude models \
	  --exclude __pycache__ --exclude .pytest_cache ./ $(PI):$(SRC)/
	ssh $(PI) 'sudo bash $(SRC)/deploy/install.sh $(SRC)'

laptop:
	uv run python -m gestmq.clients.laptop --host $(BROKER)

dashboard:
	open http://$(BROKER):8080

ap:
	ssh $(PI) 'sudo FORCE=1 bash $(SRC)/deploy/network/setup-ap.sh $(AP_PASSWORD)'

status:
	ssh $(PI) 'systemctl --no-pager status gestmq.target gestmq-detector gestmq-mapper gestmq-dashboard mosquitto'

logs:
	ssh $(PI) 'journalctl -f -u gestmq-detector -u gestmq-mapper -u mosquitto'
