.PHONY: test validate plan destroy

test:
	pytest -q lambda

validate:
	terraform fmt -check
	terraform validate

plan:
	@TF_VAR_engineer_role_arn="$${CW_ENGINEER_ROLE_ARN:?Bind CW_ENGINEER_ROLE_ARN in the exec environment}" \
		TF_VAR_observer_role_arn="$${CW_OBSERVER_ROLE_ARN:?Bind CW_OBSERVER_ROLE_ARN in the exec environment}" \
		terraform plan

destroy:
	@TF_VAR_engineer_role_arn="$${CW_ENGINEER_ROLE_ARN:?Bind CW_ENGINEER_ROLE_ARN in the exec environment}" \
		TF_VAR_observer_role_arn="$${CW_OBSERVER_ROLE_ARN:?Bind CW_OBSERVER_ROLE_ARN in the exec environment}" \
		terraform destroy
