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

.PHONY: setup test scenariusz model requirements server-local dev-broker dev-detector dev-mapper dev-laptop \
        dev-dashboard dev-lab dev-led fake watch kit group groups replay record \
        deploy laptop dashboard lab kamera ap status logs sala sala-clear \
        instrukcja slajdy pokaz pokaz-test pokaz-przyklad pokaz-start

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
	uv pip compile -q deploy/requirements-pi4.in --python-version 3.12 \
	  --python-platform aarch64-unknown-linux-gnu --generate-hashes --no-header -o deploy/requirements-pi4.txt

# whole stack on this laptop, open to the network (plan B, Windows VM tests)
server-local: model
	bash deploy/local-server.sh

# --- local development (each in its own terminal) ---
dev-broker:
	$(MOSQUITTO) -c deploy/mosquitto/dev.conf -v

dev-detector: model
	GESTMQ_PREVIEW=1 uv run python -m gestmq.detector

dev-mapper:
	uv run python -m gestmq.mapper

dev-laptop:
	uv run python -m gestmq.clients.laptop --host localhost

dev-dashboard: kit
	@echo "http://localhost:8080  (lab: /lab.html, kit: /kit/)"
	GESTMQ_LAB_CONFIG=deploy/lab.json uv run python -m gestmq.web --bind 127.0.0.1 --kit dist/kit

dev-lab:
	GESTMQ_LAB_CONFIG=deploy/lab.json uv run python -m gestmq.lab

dev-led:
	uv run python -m gestmq.clients.led --mock

fake:
	uv run python -m gestmq.tools.fake_detector --host localhost

watch:
	mosquitto_sub -h $(BROKER) -v -t 'gestmq/#' -T gestmq/detector/hand

# --- lab ---
# student kit zips into dist/kit (the Pi builds its own on deploy)
kit:
	uv run python -m gestmq.tools.build_kit dist/kit

# one group running the reference solution: make group G=g3 BROKER=gestmq.local
G ?= g1
group: kit
	cd dist/kit && rm -rf gestlab && unzip -q gestlab.zip
	GESTMQ_KIT=dist/kit/gestlab python3 lab/rozwiazanie/main.py $(G) $(BROKER)

# all four groups at once (rehearsal without students); Ctrl+C stops them
groups: kit
	cd dist/kit && rm -rf gestlab && unzip -q gestlab.zip
	trap 'kill 0' INT TERM; for g in g1 g2 g3 g4; do \
	  GESTMQ_KIT=dist/kit/gestlab python3 lab/rozwiazanie/main.py $$g $(BROKER) & done; wait

# the presenter's own program (group g0) for showing every step on the projector.
# make pokaz downloads a clean copy from the server and opens main.py; what was typed before is gone
POKAZ = dist/pokaz/gestlab
pokaz:
	rm -rf dist/pokaz && mkdir -p dist/pokaz
	curl -fsS -o dist/pokaz/gestlab.zip http://$(BROKER):8080/kit/g0/gestlab.zip
	cd dist/pokaz && unzip -q gestlab.zip
	open -t $(POKAZ)/main.py
	@echo "make pokaz-test / make pokaz-przyklad / make pokaz-start (Ctrl+C)"

pokaz-test:
	@python3 $(POKAZ)/start.py main.py --test

pokaz-przyklad:
	@python3 $(POKAZ)/przyklad.py

pokaz-start:
	@python3 $(POKAZ)/start.py main.py

# the groups' handout (pages 1-2: one sheet, printed on both sides)
CHROME ?= /Applications/Google Chrome.app/Contents/MacOS/Google Chrome
instrukcja:
	"$(CHROME)" --headless --disable-gpu --no-pdf-header-footer --allow-file-access-from-files \
	  --print-to-pdf=lab/kit/instrukcja.pdf "file://$(CURDIR)/docs/lab/instrukcja.html" 2>/dev/null
	cp lab/kit/instrukcja.pdf docs/03-instrukcja-laboratoryjna.pdf

# the lecture slides as a PDF, for a laptop without internet
slajdy:
	python3 docs/wyklad/slajdy_pdf.py "$(CHROME)" docs/05-wyklad-slajdy.pdf

# what is said at every slide, to print for the speakers
scenariusz:
	python3 docs/wyklad/scenariusz.py --md docs/09-scenariusz-wykladu.md

# play a recorded hand into the stream: make replay NAME=3_palce
NAME ?= Victory
replay:
	mosquitto_pub -h $(BROKER) -q 1 -t gestmq/lab/control -m '{"v":1,"src":"make","action":"replay","sample":"$(NAME)"}'

# record a real sample from the camera stream: make record NAME=3_palce
record:
	uv run python -m gestmq.tools.record $(NAME) --host $(BROKER)

# --- Raspberry Pi ---
deploy: requirements
	rsync -az --delete --exclude .venv --exclude .git --exclude models --exclude dist --exclude .DS_Store \
	  --exclude __pycache__ --exclude .pytest_cache ./ $(PI):$(SRC)/
	ssh $(PI) 'sudo bash $(SRC)/deploy/install.sh $(SRC)'

laptop:
	uv run python -m gestmq.clients.laptop --host $(BROKER)

dashboard:
	open http://$(BROKER):8080

lab:
	open http://$(BROKER):8080/lab.html

# aim the camera: its live picture in a window here, with hints (q ends). Goes through SSH only;
# the detector on the Pi stops for that time and starts again afterwards
kamera: model
	@ssh $(PI) 'sudo systemctl stop gestmq-detector; trap "sudo systemctl start gestmq-detector" EXIT HUP INT TERM PIPE; \
	  set -a; . /etc/gestmq/gestmq.env; cd /opt/gestmq && .venv/bin/python -m gestmq.tools.aim --send 2>/dev/null' \
	  | uv run python -m gestmq.tools.aim 2>/dev/null

ap:
	ssh $(PI) 'sudo FORCE=1 bash $(SRC)/deploy/network/setup-ap.sh $(AP_PASSWORD)'

# reports of sprawdz.bat from the lab PCs (rehearsal in the room); sala-clear starts a fresh round
sala:
	uv run python -m gestmq.tools.preflight --host $(BROKER)

sala-clear:
	uv run python -m gestmq.tools.preflight --host $(BROKER) --clear

status:
	ssh $(PI) 'systemctl --no-pager status gestmq.target gestmq-detector gestmq-mapper gestmq-lab gestmq-led gestmq-dashboard mosquitto'

logs:
	ssh $(PI) 'journalctl -f -u gestmq-detector -u gestmq-mapper -u gestmq-lab -u gestmq-led -u mosquitto'
