package softwareworkbench.decision

default decision := {"action": "implement", "arguments": {"facts": input.facts}, "rationale": "Facts are available.", "policy_version": "rego-v1"}

decision := {"action": "finish", "arguments": {}, "rationale": "The goal is already complete.", "policy_version": "rego-v1"} if input.completed
decision := {"action": "repair", "arguments": {"reason": "attempt-limit"}, "rationale": "The retry limit is reached.", "policy_version": "rego-v1"} if input.attempts >= input.max_attempts
decision := {"action": "inspect", "arguments": {"goal": input.goal}, "rationale": "Facts are required.", "policy_version": "rego-v1"} if count(input.facts) == 0
