import re
from typing import List, Dict, Any, Optional
from backend.models.schemas import (
    ProjectMetadata,
    Stage1AnalysisResult,
    Stage2CustomizationResult,
    SkillCategory,
    TunedExperience
)
from backend.llm.base import BaseLLMClient, _parse_and_structure_raw_jd
from backend.services.fact_registry import CandidateFactRegistry
from backend.services.scoring import DeterministicScorer


class MockLLMClient(BaseLLMClient):
    """
    High-fidelity deterministic local engine for local development & offline testing.
    Uses the Stage 0 Raw Job Posting Structurer and DeterministicScorer (0.40T+0.25R+0.20D+0.15K)
    to rank projects and tailor Profile Summary, Skills, and Experience bullets cleanly.
    """
    provider_name = "mock"

    def analyze_and_select(
        self,
        job_description: str,
        master_parsed: Dict[str, Any],
        projects: List[ProjectMetadata]
    ) -> Stage1AnalysisResult:
        structured = _parse_and_structure_raw_jd(job_description)
        jd_lower = structured["cleaned_jd_text"].lower()
        target_role = structured["clean_role_title"]
        target_company = structured["target_company"]
        role_family = structured["role_family"]
        found_tech = structured["key_technical_requirements"]
        key_resp = structured["key_responsibilities"]

        fact_registry = CandidateFactRegistry.build(master_parsed, projects=projects)
        project_scores = DeterministicScorer.rank_projects(projects, structured, job_description)
        requirement_matrix = DeterministicScorer.build_requirement_matrix(structured, fact_registry, projects)

        projects_by_id = {p.id: p for p in projects}
        top_breakdown = project_scores[0] if project_scores else None
        slot1_project = projects_by_id.get(top_breakdown.project_id) if top_breakdown else None
        slot1_id = slot1_project.id if slot1_project else "gitlab_k8s_platform"
        slot1_score_note = (
            f"Deterministic relevance score: {top_breakdown.score}/100 "
            f"(T={top_breakdown.technical_overlap}, R={top_breakdown.responsibility_alignment}, "
            f"D={top_breakdown.domain_relevance}, K={top_breakdown.keyword_coverage})."
            if top_breakdown else ""
        )
        if top_breakdown and not top_breakdown.meets_threshold:
            slot1_score_note += " Note: Below minimum relevance threshold; selected closest portfolio match."

        # Determine Slot 2: Custom JD-Tailored Proposed Project (Under Development)
        proposed_proj = structured.get("proposed_project", {})
        gap_tech = None
        for candidate_gap in ["gRPC", "GraphQL", "Apache Spark", "Rust", "WebSockets"]:
            if candidate_gap.lower() in jd_lower:
                gap_tech = candidate_gap
                break

        slot2_is_proposed = True
        slot2_project_id = None
        if gap_tech:
            slot2_proposed_title = f"High-Throughput {gap_tech} Service & Integration Test Harness (Under Development)"
            slot2_proposed_tech = [gap_tech, "Python", "Docker", "PostgreSQL"]
            slot2_proposed_plan = f"Achievable 1-2 day prototype: Implements core {gap_tech} endpoints with schema validation, connection pooling, and automated integration test coverage in Docker."
            slot2_rationale = f"Job description specifically calls for {gap_tech}. Proposing a targeted implementation to demonstrate immediate hands-on capability."
        else:
            slot2_proposed_title = proposed_proj.get("title", "Automated Operations & Dispatch Workflow Tracker (Under Development)")
            slot2_proposed_tech = proposed_proj.get("technologies", ["Python", "SQL", "Power BI"])
            slot2_proposed_plan = proposed_proj.get("plan", "Targeted prototype addressing core job description workflows.")
            slot2_rationale = proposed_proj.get("rationale", "Custom-designed project tailored directly to the target job description.")

        return Stage1AnalysisResult(
            target_role_title=target_role,
            target_company=target_company,
            role_family=role_family,
            key_technical_requirements=found_tech[:6],
            key_responsibilities=key_resp,
            slot1_project_id=slot1_id,
            slot1_rationale=(
                f"Project '{slot1_project.title if slot1_project else slot1_id}' exhibits direct alignment with target stack: "
                f"{', '.join(slot1_project.technologies if slot1_project else [])}. {slot1_score_note}"
            ).strip(),
            slot2_is_proposed=slot2_is_proposed,
            slot2_project_id=slot2_project_id,
            slot2_rationale=slot2_rationale,
            slot2_proposed_title=slot2_proposed_title,
            slot2_proposed_technologies=slot2_proposed_tech,
            slot2_proposed_plan=slot2_proposed_plan,
            requirement_matrix=requirement_matrix,
            project_scores=project_scores,
        )

    def customize_sections(
        self,
        job_description: str,
        master_parsed: Dict[str, Any],
        stage1_result: Stage1AnalysisResult,
        projects: List[ProjectMetadata]
    ) -> Stage2CustomizationResult:
        projects_by_id = {p.id: p for p in projects}
        structured = _parse_and_structure_raw_jd(job_description)
        jd_lower = structured["cleaned_jd_text"].lower()
        role_family = getattr(stage1_result, "role_family", None) or structured["role_family"]
        named_software = structured["named_software"]
        sw_bridge = f"{', '.join(named_software)}, " if named_software else ""

        # 1. Adapt Professional Summary according to role_family
        if role_family == "service_dispatch":
            tailored_summary = (
                f"{stage1_result.target_role_title} with over 3 years of high-volume operations, 24/7 dispatch, and emergency service "
                "coordination experience, paired with leadership as an Acting Assistant Manager and IT Coordinator. Proven ability to serve "
                "as the central communication hub between customers, field technicians, and office teams, answering inbound calls, scheduling "
                "and dispatching plumbing, HVAC, and mechanical technicians, balancing workload and same-day emergency priorities, and following "
                "work orders from booking through completion. Experienced maintaining accurate job records, customer arrival updates, dispatch notes, "
                f"and service logs within computerized service management software (equivalent to {sw_bridge}MRI Angus, and WPM Plus), coordinating "
                "parts and vendor communications, and driving workflow improvements backed by strong computer skills (Computer Information Systems, 4.1/4.3 GPA)."
            )
        elif role_family == "facilities":
            tailored_summary = (
                f"{stage1_result.target_role_title} with over 3 years of hands-on commercial property operations experience, "
                "paired with leadership as an Acting Assistant Manager and Security Supervisor. Proven expertise conducting "
                "daily building and mechanical room rounds (chillers, boilers, pumps, AHUs), managing building automation systems "
                "(BAS/BMS), coordinating trade contractors across HVAC, plumbing, and electrical, and maintaining strict OH&S compliance. "
                "Certified in Occupational First Aid (OFA Level 1) and holds a valid BC Driver's License "
                "with a reliable personal vehicle. Computer Information Systems background (4.1/4.3 GPA) focused on preventative maintenance "
                "workflows and computerized building operations."
            )
        else:
            primary_tech = ", ".join(stage1_result.key_technical_requirements[:4])
            tailored_summary = (
                f"{stage1_result.target_role_title} and Computer Information Systems graduate (4.1/4.3 GPA) with hands-on systems, networking, "
                f"and cloud infrastructure experience. Demonstrated expertise in {primary_tech}, with a focus on high throughput, zero-downtime reliability, "
                "and automated operational workflows. Adept at aligning technical architecture with business demands while maintaining rigorous operational standards."
            )

        # 2. Reorganize & Tailor Technical Skills based on role_family & JD relevance
        original_skills = master_parsed.get("skills", [])
        tuned_categories: List[SkillCategory] = []
        if role_family == "service_dispatch":
            sw_list = named_software + ["MRI Angus", "WPM Plus", "Enterprise CMMS"]
            sw_str = f"Service & Dispatch Software ({', '.join(dict.fromkeys(sw_list))})"
            tuned_categories = [
                SkillCategory(
                    category_name="Core Competencies",
                    skills=[
                        "Service Coordination & Technician Dispatching",
                        "Emergency & Same-Day Service Scheduling",
                        "High-Volume Inbound Calls & Customer Communication",
                        "Work Order Tracking (Booking to Completion)",
                        "Workload Balancing & Route/Schedule Adjustments",
                        "Parts, Materials & Vendor Coordination",
                        "Data Entry Accuracy & Dispatch Logging",
                        "Process & Workflow Improvement"
                    ]
                ),
                SkillCategory(
                    category_name="Dispatch, Scheduling & Service Operations",
                    skills=[
                        sw_str,
                        "Plumbing, HVAC & Mechanical Service Terminology",
                        "Customer Appointment & Arrival Updates",
                        "Real-Time Field Technician Monitoring",
                        "Escalation Resolution & SLA Management",
                        "Valid BC Driver's License & Reliable Vehicle"
                    ]
                ),
                SkillCategory(
                    category_name="Technical & Computer Proficiency",
                    skills=[
                        "Strong Multi-System Software Adaptability",
                        "Microsoft 365 (Excel, Outlook, Teams)",
                        "CRM & Ticketing Databases",
                        "SQL",
                        "Power BI",
                        "Python",
                        "Automated Workflow & Log Reporting"
                    ]
                )
            ]
        else:
            for cat in original_skills:
                cat_name = cat["category"]
                if cat_name.isupper():
                    cat_name = cat_name.title()
                skills_list = cat["skills"]
                sorted_skills = sorted(skills_list, key=lambda s: 0 if s.lower() in jd_lower else 1)
                tuned_categories.append(SkillCategory(
                    category_name=cat_name,
                    skills=sorted_skills
                ))

        # 3. Tune Experience Bullets (Preserve all employers, titles, dates, locations)
        tuned_experiences: List[TunedExperience] = []
        for exp in master_parsed.get("experiences", []):
            comp_name = exp.get("company", "")
            if role_family == "service_dispatch" and "GuardTeck" in comp_name:
                sw_equiv = f"{', '.join(named_software)}, MRI Angus, and WPM Plus" if named_software else "Vonigo, MRI Angus, and WPM Plus"
                tuned_bullets = [
                    "Served as the central communication and dispatch hub across high-traffic commercial operations, answering incoming calls and inquiries professionally while coordinating field personnel and plumbing, HVAC, and electrical service technicians.",
                    "Scheduled and dispatched service and field personnel, balancing technician availability, workload, and urgent emergency or same-day service priorities while monitoring real-time progress and making schedule adjustments throughout the day.",
                    f"Maintained accurate job records, customer arrival updates, dispatch notes, and service logs within computerized service management workflows equivalent to {sw_equiv}, following work orders from initial booking through completion.",
                    "Coordinated vendor communications, parts/materials readiness, and workflow improvements with technicians, management, and administrative staff to maintain exceptional service standards and customer satisfaction."
                ]
            elif role_family == "service_dispatch" and "ULO Real Estate" in comp_name:
                tuned_bullets = [
                    "Manage multi-system software platforms, cloud databases, and remote operational workflows to ensure 100% data accuracy, system reliability, and seamless communication between office and field teams.",
                    "Coordinate inbound technical and service support tickets from booking through resolution, maintaining detailed service logs and recommending workflow improvements to boost daily operational efficiency.",
                    "Collaborate with vendors, external contractors, and administrative staff to streamline scheduling, system onboarding, and standard operating procedures."
                ]
            else:
                tuned_bullets = []
                if role_family == "facilities" and "GuardTeck" in comp_name:
                    has_mech_rounds = any("chillers" in b.lower() for b in exp["bullets"])
                    has_cmms = any("mri angus" in b.lower() for b in exp["bullets"])
                    if not has_mech_rounds and not any("daily building rounds" in b.lower() for b in exp["bullets"]):
                        tuned_bullets.append(
                            "Conducted daily building rounds and mechanical room inspections across commercial properties, "
                            "inspecting and logging operating parameters for chillers, cooling towers, AHUs, boilers, and pumps "
                            "while monitoring building exteriors, envelopes, and grounds."
                        )
                    if not has_cmms:
                        tuned_bullets.append(
                            "Managed computerized work order dispatch and preventative maintenance logging utilizing enterprise "
                            "CMMS workflows equivalent to MRI Angus and WPM Plus, coordinating HVAC, plumbing, electrical, and fire/life-safety trade contractors."
                        )
                for b in exp["bullets"]:
                    polished = b.strip()
                    if not polished or polished == ".":
                        continue
                    polished = polished.replace("directly analogous to AI adoption facilitation with business stakeholders", "").strip()
                    polished = re.sub(
                        r'\(directly transferable to Angus and WPM Plus\)',
                        'utilizing enterprise CMMS workflows equivalent to MRI Angus and WPM Plus',
                        polished,
                        flags=re.I
                    )
                    if role_family == "facilities" and "GuardTeck" in comp_name:
                        if "daily building rounds" in polished.lower() and "chillers" not in polished.lower():
                            polished = (
                                "Conducted daily building rounds and mechanical room inspections across commercial properties, "
                                "inspecting and logging operating parameters for chillers, cooling towers, AHUs, boilers, and pumps "
                                "while monitoring building exteriors, envelopes, and grounds."
                            )
                    tuned_bullets.append(polished)

            tuned_experiences.append(TunedExperience(
                company=exp["company"],
                title=exp["title"],
                date_range=exp["date_range"],
                location=exp["location"],
                bullets=tuned_bullets
            ))

        # Enforce reverse-chronological order via deterministic date parsing
        from backend.services.validator import ResumeValidator
        tuned_experiences.sort(
            key=lambda e: ResumeValidator._parse_date_sort_key(e.date_range),
            reverse=True
        )

        # 4. Build Projects: Slot 1
        p1 = projects_by_id.get(stage1_result.slot1_project_id, projects[0] if projects else None)
        slot1_title = p1.title if p1 else "Key Operations Project"
        slot1_bullets = []
        if p1 and p1.full_markdown:
            for line in p1.full_markdown.splitlines():
                line_s = line.strip()
                if line_s.startswith("- ") or line_s.startswith("* "):
                    cleaned = line_s[2:].strip()
                    cleaned = cleaned.replace("directly analogous to AI adoption facilitation with business stakeholders", "").strip()
                    if cleaned and cleaned != ".":
                        slot1_bullets.append(cleaned)
        if not slot1_bullets:
            slot1_bullets = [
                "Streamlined incident logging, preventative maintenance schedules, and computerized building control metrics.",
                "Standardized maintenance workflows and compliance reporting in full alignment with enterprise standards."
            ]

        # Slot 2: Custom JD-Fit Proposed Project (Under Development)
        proposed_proj = structured.get("proposed_project", {})
        raw_slot2_title = (
            stage1_result.slot2_proposed_title
            or proposed_proj.get("title")
            or "Automated Operations & Dispatch Workflow Tracker (Under Development)"
        )
        if "(under development)" not in raw_slot2_title.lower():
            slot2_title = f"{raw_slot2_title.strip()} (Under Development)"
        else:
            slot2_title = raw_slot2_title.strip()

        slot2_technologies = (
            stage1_result.slot2_proposed_technologies
            or proposed_proj.get("technologies")
            or ["Python", "SQL", "Power BI"]
        )
        slot2_bullets = list(proposed_proj.get("bullets") or [
            f"Developing a targeted operational workflow and scheduling solution using {', '.join(slot2_technologies[:3])}.",
            f"Architecture: {stage1_result.slot2_proposed_plan or proposed_proj.get('plan', 'End-to-end work-order lifecycle tracking.')}",
            "Deliverables: Automated status tracking, SLA alerting, and interactive KPI reporting dashboards."
        ])
        slot2_is_proposed = True

        return Stage2CustomizationResult(
            tailored_summary=tailored_summary,
            skill_categories=tuned_categories,
            experiences=tuned_experiences,
            slot1_title=slot1_title,
            slot1_technologies=p1.technologies if p1 else [],
            slot1_bullets=slot1_bullets,
            slot2_title=slot2_title,
            slot2_technologies=slot2_technologies,
            slot2_bullets=slot2_bullets,
            slot2_is_proposed=slot2_is_proposed
        )

    def generate_cover_letter(
        self,
        job_description: str,
        resume_markdown: str,
        additional_notes: Optional[str] = None
    ) -> Dict[str, Any]:
        from datetime import datetime
        current_date = datetime.now().strftime("%B %d, %Y")

        structured = _parse_and_structure_raw_jd(job_description)
        target_company = structured["target_company"] or "Hiring Team"
        target_role = structured["clean_role_title"]
        role_family = structured["role_family"]
        named_software = structured["named_software"]
        sw_text = f"{', '.join(named_software)}, " if named_software else "Vonigo, "

        if role_family == "service_dispatch":
            body_p1 = (
                f"I am applying for the {target_role} position at {target_company}. I recently completed my Computer Information Systems degree "
                "at the University of the Fraser Valley (4.1/4.3 GPA, 4x Dean's List) while spending over three years working as an Acting Assistant Manager, "
                "Security Supervisor, and IT Coordinator managing 24/7 dispatch and urgent service requests."
            )
            body_p2 = (
                f"In my daily work, I have answered high-volume calls, scheduled and dispatched field personnel and plumbing, HVAC, and mechanical "
                f"technicians, adjusted schedules for same-day emergencies, and tracked work orders from booking to completion in computerized "
                f"dispatch tools ({sw_text}MRI Angus, WPM Plus)."
            )
            body_p3 = (
                f"With my systems background, I pick up new dispatch software quickly, keep clean job logs, and stay calm when call volumes spike. "
                f"I would appreciate a brief call to discuss how I can support your dispatch desk at {target_company}."
            )
        elif role_family == "facilities":
            body_p1 = (
                f"I am writing to apply for the {target_role} role at {target_company}. I completed my Computer Information Systems degree at the "
                "University of the Fraser Valley (4.1/4.3 GPA, 4x Dean's List) while working over three years in commercial property operations as an "
                "Acting Assistant Manager and Security Supervisor."
            )
            body_p2 = (
                "Across those properties, I conducted daily building and mechanical room rounds (boilers, chillers, pumps, AHUs), monitored BAS/BMS "
                "alerts, coordinated HVAC, plumbing, and electrical contractors through MRI Angus and WPM Plus, and supported life-safety and OH&S compliance. "
                "I hold OFA Level 1 certification, a clean BC Driver's License, and a reliable vehicle."
            )
            body_p3 = (
                f"I enjoy hands-on building operations and using practical reporting tools to keep preventative maintenance schedules on track. "
                f"I would welcome the chance to speak with you about how I can contribute on site at {target_company}."
            )
        else:
            body_p1 = (
                f"I am applying for the {target_role} role at {target_company}. I recently graduated with a Bachelor of Computer Information Systems "
                "from the University of the Fraser Valley (4.1/4.3 GPA, 4x Dean's List), alongside practical experience as a part-time IT Coordinator "
                "and Security Supervisor."
            )
            body_p2 = (
                "My recent work focuses on Python, SQL, Docker, Kubernetes, Azure, and Power BI reporting. I have built automated data pipelines, "
                "containerized services, and endpoint monitoring workflows while supporting remote teams with Active Directory, VPNs, and technical documentation."
            )
            body_p3 = (
                f"I learn new codebases and infrastructure stacks quickly and take ownership of testing and reliability. "
                f"I would welcome a short conversation to discuss how my background fits {target_company}."
            )

        cover_letter_md = f"""# Manbir Singh Sidhu
Surrey, BC | +1 778-956-1186 | manbirs285@gmail.com | [LinkedIn](https://www.linkedin.com/in/manbir-singh-sidhu/) | [GitHub](https://github.com/SidhuManbirSingh/SidhuManbirSingh/)

{current_date}

Hiring Team
{target_company}

RE: Application for {target_role}

Dear Hiring Team,

{body_p1}

{body_p2}

{body_p3}

Sincerely,

Manbir Singh Sidhu"""

        return {
            "cover_letter_markdown": cover_letter_md.strip(),
            "target_role_title": target_role,
            "target_company": target_company
        }

    def generate_outreach(
        self,
        job_description: str,
        resume_markdown: str,
        additional_notes: Optional[str] = None
    ) -> Dict[str, Any]:
        structured = _parse_and_structure_raw_jd(job_description)
        target_company = structured["target_company"] or "your team"
        target_role = structured["clean_role_title"]
        role_family = structured["role_family"]
        named_software = structured["named_software"]
        sw_text = f"{', '.join(named_software)}, " if named_software else "Vonigo, "

        if role_family == "service_dispatch":
            linkedin_message = (
                f"Hi Hiring Team,\n\n"
                f"I came across the {target_role} opening at {target_company} and wanted to reach out directly. "
                f"I recently graduated with a Computer Information Systems degree (4.1/4.3 GPA, 4-time Dean's List), "
                f"pairing strong multi-system computer skills with 3+ years of high-volume dispatch, emergency service coordination, "
                f"and field technician scheduling, tracking work orders from booking through completion in computerized dispatch systems ({sw_text}Angus/WPM).\n\n"
                f"I pick up new software quickly and stay composed under high call volumes.\n\n"
                f"Would you be open to connecting or having a brief 5-minute chat?\n\n"
                f"Best regards,\nManbir Singh Sidhu\n+1 778-956-1186 | https://www.linkedin.com/in/manbir-singh-sidhu/ | https://github.com/SidhuManbirSingh/SidhuManbirSingh/"
            )

            email_subject = f"Application: {target_role} - Manbir Singh Sidhu (3+ Yrs Dispatch & Service Coordination | 4.1/4.3 GPA)"
            email_body = (
                f"Dear {target_company} Hiring Team,\n\n"
                f"I am reaching out regarding the {target_role} position at {target_company}. "
                f"I recently graduated with a Computer Information Systems degree from the University of the Fraser Valley (4.1/4.3 GPA, 4x Dean's List) "
                f"while spending the past three years working as an Acting Assistant Manager, Supervisor, and IT Coordinator managing real-time dispatch, "
                f"emergency escalations, and trade technician coordination.\n\n"
                f"Your posting highlights serving as the central communication hub between customers, field technicians, and office staff: scheduling appointments, "
                f"coordinating emergency and same-day plumbing/service requests, and tracking work orders from booking through completion. In my daily operations, "
                f"I have managed inbound inquiries, dispatched plumbing, HVAC, and field personnel, coordinated vendor/parts availability, and maintained detailed "
                f"service logs in enterprise dispatch platforms ({sw_text}MRI Angus, WPM Plus).\n\n"
                f"Because of my Computer Information Systems background, I pick up new dispatch and field service software rapidly with high data entry accuracy. "
                f"I would welcome 10-15 minutes to discuss how my dispatch experience can support {target_company}.\n\n"
                f"Sincerely,\n\n"
                f"Manbir Singh Sidhu\n"
                f"Surrey, BC | +1 778-956-1186\n"
                f"manbirs285@gmail.com\n"
                f"LinkedIn: https://www.linkedin.com/in/manbir-singh-sidhu/\n"
                f"GitHub: https://github.com/SidhuManbirSingh/SidhuManbirSingh/"
            )
        elif role_family == "facilities":
            linkedin_message = (
                f"Hi Hiring Team,\n\n"
                f"I came across the {target_role} opening at {target_company} and wanted to reach out directly. "
                f"I recently graduated with a Computer Information Systems degree (4.1/4.3 GPA, 4-time Dean's List), "
                f"pairing technical systems knowledge with 3+ years of commercial facility operations, including "
                f"mechanical room inspections (pumps, boilers, HVAC), BMS/BAS monitoring, trade contractor dispatch (Angus/WPM), "
                f"and life-safety protocols.\n\n"
                f"I hold an OFA Level 1 certification, clean BC driver's license, and reliable vehicle.\n\n"
                f"Would you be open to connecting or having a brief 5-minute chat?\n\n"
                f"Best regards,\nManbir Singh Sidhu\n+1 778-956-1186 | https://www.linkedin.com/in/manbir-singh-sidhu/ | https://github.com/SidhuManbirSingh/SidhuManbirSingh/"
            )

            email_subject = f"Application: {target_role} - Manbir Singh Sidhu (4.1/4.3 GPA | 3+ Yrs Commercial Operations)"
            email_body = (
                f"Dear {target_company} Hiring Team,\n\n"
                f"I am writing to express my interest in the {target_role} position at {target_company}. "
                f"I recently completed my Computer Information Systems degree at the University of the Fraser Valley with a 4.1/4.3 GPA "
                f"(consecutive Dean's List honors) while working the last three years in the field "
                f"as an Acting Assistant Manager and Security Supervisor across commercial real estate properties.\n\n"
                f"Your posting highlights proactive building control systems (BAS/BMS), preventative maintenance scheduling, and trade dispatch. "
                f"In my daily operational rounds, I actively monitored mechanical rooms (boilers, pumps, air handlers), coordinated emergency and scheduled "
                f"trade repairs via computerized work order systems (Angus, WPM Plus), and enforced life-safety and OH&S standards under real-world conditions. "
                f"With an OFA-1 first aid certification, a clean BC Driver's License, and a reliable personal vehicle, I am ready to step onto your site and "
                f"deliver immediate reliability.\n\n"
                f"I would welcome the opportunity to speak with you for 10-15 minutes to discuss how my hands-on "
                f"experience can support {target_company}.\n\n"
                f"Sincerely,\n\n"
                f"Manbir Singh Sidhu\n"
                f"Surrey, BC | +1 778-956-1186\n"
                f"manbirs285@gmail.com\n"
                f"LinkedIn: https://www.linkedin.com/in/manbir-singh-sidhu/\n"
                f"GitHub: https://github.com/SidhuManbirSingh/SidhuManbirSingh/"
            )
        else:
            linkedin_message = (
                f"Hi Hiring Team,\n\n"
                f"I noticed the {target_role} opening at {target_company} and wanted to reach out. "
                f"I am a recent Computer Information Systems graduate (4.1/4.3 GPA, 4-time consecutive Dean's List) "
                f"with hands-on experience building reliable backend services and cloud pipelines using Python, SQL, Docker, "
                f"Kubernetes, and automated monitoring.\n\n"
                f"Would you be open to connecting or a quick 5-minute introductory call?\n\n"
                f"Best regards,\nManbir Singh Sidhu\n+1 778-956-1186 | https://www.linkedin.com/in/manbir-singh-sidhu/ | https://github.com/SidhuManbirSingh/SidhuManbirSingh/"
            )

            email_subject = f"Application: {target_role} - Manbir Singh Sidhu (4.1/4.3 GPA | CIS Graduate)"
            email_body = (
                f"Dear {target_company} Hiring Team,\n\n"
                f"I am writing to express my interest in the {target_role} opportunity at {target_company}. "
                f"I recently graduated with a Bachelor's in Computer Information Systems (Systems & Networking) from the University of the "
                f"Fraser Valley, maintaining a 4.1/4.3 GPA and 4 consecutive Dean's List awards.\n\n"
                f"My focus has been building reliable backend systems, containerized services (Docker, Kubernetes, Python), and cloud infrastructure. "
                f"I have practical experience coordinating remote systems, building SQL/Power BI analytics pipelines, and automating operational "
                f"deployments with high precision and test coverage.\n\n"
                f"I would appreciate 10-15 minutes of your time to discuss how my technical foundation and hands-on experience can contribute at {target_company}.\n\n"
                f"Sincerely,\n\n"
                f"Manbir Singh Sidhu\n"
                f"Surrey, BC | +1 778-956-1186\n"
                f"manbirs285@gmail.com\n"
                f"LinkedIn: https://www.linkedin.com/in/manbir-singh-sidhu/\n"
                f"GitHub: https://github.com/SidhuManbirSingh/SidhuManbirSingh/"
            )

        return {
            "linkedin_message": linkedin_message.strip(),
            "email_subject": email_subject.strip(),
            "email_body": email_body.strip(),
            "target_role_title": target_role,
            "target_company": target_company
        }

