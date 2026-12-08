.PHONY: test demo demo-language run
test:
	python3 -m unittest
demo:
	python3 -m service demo
demo-language:
	python3 scripts/generate_language_fixture.py
	python3 -m service --db state/language-rollout.sqlite3 demo --scenario fixtures/language-rollout.json
run:
	python3 -m service serve
