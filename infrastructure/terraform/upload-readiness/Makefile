.PHONY: test validate plan destroy

test:
	pytest -q lambda

validate:
	terraform fmt -check
	terraform validate

plan:
	terraform plan

destroy:
	terraform destroy
