# AutoShield AI: LangGraph workflow

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	supervisor(supervisor)
	quote_agent(quote_agent)
	quote_agent_tools(quote_agent_tools<hr/><small><em>__tools = vehicle_lookup, location_zone, calculate_premium, third_party_premium</em></small>)
	claims_agent(claims_agent)
	claims_agent_tools(claims_agent_tools<hr/><small><em>__tools = verify_policy, analyze_damage_image, estimate_payout, file_claim</em></small>)
	policy_qa_agent(policy_qa_agent)
	policy_qa_agent_tools(policy_qa_agent_tools<hr/><small><em>__tools = policy_kb_search</em></small>)
	__end__([<p>__end__</p>]):::last
	__start__ --> supervisor;
	claims_agent -.-> __end__;
	claims_agent -. &nbsp;tools&nbsp; .-> claims_agent_tools;
	claims_agent_tools --> claims_agent;
	policy_qa_agent -.-> __end__;
	policy_qa_agent -. &nbsp;tools&nbsp; .-> policy_qa_agent_tools;
	policy_qa_agent_tools --> policy_qa_agent;
	quote_agent -.-> __end__;
	quote_agent -. &nbsp;tools&nbsp; .-> quote_agent_tools;
	quote_agent_tools --> quote_agent;
	supervisor -.-> claims_agent;
	supervisor -.-> policy_qa_agent;
	supervisor -.-> quote_agent;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```
