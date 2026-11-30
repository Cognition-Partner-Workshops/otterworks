# Platform policy for Dockerfiles. The pipeline runs
#   conftest test --parser dockerfile --policy policy/conftest --data <standards> --namespace platform.dockerfile Dockerfile
package platform.dockerfile

import rego.v1

# conftest hands over the instruction list directly; `conftest parse` wraps it
# in an outer list, so accept both shapes.
instructions := input[0] if is_array(input[0])

instructions := input if not is_array(input[0])

froms := [i | some i in instructions; i.Cmd == "from"]

earlier_parent(child, parent) if {
	parent.Stage < child.Stage
	count(parent.Value) == 3
	lower(parent.Value[1]) == "as"
	lower(parent.Value[2]) == lower(child.Value[0])
}

parents := {stage.Stage: {parent.Stage | some parent in froms; earlier_parent(stage, parent)} |
	some stage in froms
}

approved contains img.image if {
	some img in data.base_images
	img.stage in {"build", "runtime"}
	regex.match(`^[^@\s]+@sha256:[0-9a-f]{64}$`, img.image)
}

runtime contains img.image if {
	some img in data.base_images
	img.stage == "runtime"
	approved[img.image]
}

deny contains "BASE-01 the Dockerfile has no FROM instruction" if count(froms) == 0

deny contains msg if {
	some i in froms
	ref := i.Value[0]
	count(parents[i.Stage]) == 0
	not approved[ref]
	msg := sprintf("BASE-01 FROM %s is not an approved base image pinned by digest (see platform/standards/base-images.yaml)", [ref])
}

final_stage := max({i.Stage | some i in froms})

deny contains msg if {
	ancestors := graph.reachable(parents, {final_stage})
	some i in froms
	ancestors[i.Stage]
	count(parents[i.Stage]) == 0
	ref := i.Value[0]
	approved[ref]
	not runtime[ref]
	msg := sprintf("BASE-03 the final stage is based on build-only image %s; use an approved runtime base", [ref])
}

final_users := [u | some u in instructions; u.Cmd == "user"; u.Stage == final_stage]

deny contains "BASE-02 the final stage never sets USER; images run as a numeric non-root user" if {
	count(final_users) == 0
}

deny contains msg if {
	u := final_users[count(final_users) - 1]
	user := split(u.Value[0], ":")[0]
	not non_root_numeric(user)
	msg := sprintf("BASE-02 the final stage runs as USER %s; use a numeric uid other than 0", [u.Value[0]])
}

non_root_numeric(user) if {
	regex.match(`^[0-9]*[1-9][0-9]*$`, user)
	to_number(user) <= 2147483647
}

deny contains msg if {
	some i in instructions
	i.Cmd in {"env", "arg"}
	some v in i.Value
	regex.match(`(?i)(password|passwd|secret|token|api[_-]?key)`, v)
	msg := sprintf("SECRET-04 %s %v bakes a credential name into the image; pass it at runtime from the secret store", [upper(i.Cmd), i.Value])
}
