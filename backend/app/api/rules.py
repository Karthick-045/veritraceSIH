from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.rbac import require_admin
from app.models.models import ApplicationCase, Document, ExtractedField, User, ValidationRule
from app.rules.dynamic_rule import (
    DynamicRule,
    DynamicRuleDefinition,
    parse_rule_document,
    serialize_rule_document,
)
from app.rules.registry import RULE_REGISTRY
from app.schemas.schemas import (
    ApiResponse,
    RuleImportRequest,
    RulePreviewRequest,
    ValidationRuleCreate,
    ValidationRuleOut,
    ValidationRuleUpdate,
)
from app.services.rule_engine import RuleEngine

router = APIRouter(prefix="/rules", tags=["Validation Rules"])


def _to_rule_out(rule: ValidationRule) -> ValidationRuleOut:
    builtin_rule = RULE_REGISTRY.get(rule.rule_code)
    params = rule.parameters
    if params is None and builtin_rule and getattr(builtin_rule, "default_parameters", None):
        params = dict(builtin_rule.default_parameters)
    return ValidationRuleOut(
        id=rule.id,
        rule_code=rule.rule_code,
        name=rule.name,
        description=rule.description,
        version=rule.version,
        is_active=rule.is_active,
        severity=rule.severity,
        parameters=params,
        is_builtin=rule.rule_code in RULE_REGISTRY,
    )


def _bump_minor_version(version: str) -> str:
    parts = version.strip().split(".")
    if len(parts) == 2 and parts[1].isdigit():
        return f"{parts[0]}.{int(parts[1]) + 1}"
    return f"{version}.1"


@router.get("", response_model=ApiResponse[list[ValidationRuleOut]])
def list_rules(db: Session = Depends(get_db)):
    db_rules = db.query(ValidationRule).all()
    existing_codes = {r.rule_code for r in db_rules}
    added = False
    for r in RULE_REGISTRY.values():
        if r.rule_code not in existing_codes:
            rule_obj = ValidationRule(
                rule_code=r.rule_code,
                name=r.name,
                description=r.description,
                version=r.version,
                is_active=True,
                severity=r.severity,
                parameters=dict(r.default_parameters) if getattr(r, "default_parameters", None) else None,
            )
            db.add(rule_obj)
            added = True
    if added:
        db.commit()
        db_rules = db.query(ValidationRule).all()

    return ApiResponse(data=[_to_rule_out(r) for r in db_rules])


@router.post("", response_model=ApiResponse[ValidationRuleOut], status_code=status.HTTP_201_CREATED)
def create_rule(
    payload: ValidationRuleCreate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    if payload.rule_code in RULE_REGISTRY:
        raise HTTPException(
            status_code=409,
            detail=f"Rule code '{payload.rule_code}' is reserved by a built-in rule.",
        )
    existing = db.query(ValidationRule).filter(ValidationRule.rule_code == payload.rule_code).first()
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"Rule with code '{payload.rule_code}' already exists.",
        )

    try:
        validated_spec = DynamicRuleDefinition.model_validate(payload.parameters)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid dynamic rule parameters: {exc}") from exc

    rule = ValidationRule(
        rule_code=payload.rule_code.strip(),
        name=payload.name.strip(),
        description=payload.description.strip(),
        version=payload.version.strip(),
        is_active=payload.is_active,
        severity=payload.severity,
        parameters=validated_spec.model_dump(exclude_none=True),
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return ApiResponse(data=_to_rule_out(rule))


@router.post("/import", response_model=ApiResponse[ValidationRuleOut])
def import_rule_from_dsl(
    payload: RuleImportRequest,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    try:
        parsed = parse_rule_document(payload.content, payload.format)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid {payload.format.upper()} syntax: {exc}") from exc

    rule_code = str(parsed.get("rule_code", "")).strip()
    if not rule_code:
        raise HTTPException(status_code=400, detail="Imported rule definition must include 'rule_code'.")

    existing = db.query(ValidationRule).filter(ValidationRule.rule_code == rule_code).first()
    params = parsed.get("parameters")
    if params is None:
        raise HTTPException(status_code=400, detail="Imported rule definition must include 'parameters'.")

    # Validate dynamic rule spec if not a built-in rule
    if rule_code not in RULE_REGISTRY:
        try:
            params = DynamicRuleDefinition.model_validate(params).model_dump(exclude_none=True)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid dynamic rule parameters: {exc}") from exc

    if existing:
        if not payload.upsert:
            raise HTTPException(status_code=409, detail=f"Rule '{rule_code}' already exists.")
        if parsed.get("name"):
            existing.name = str(parsed["name"]).strip()
        if parsed.get("description"):
            existing.description = str(parsed["description"]).strip()
        if parsed.get("severity"):
            existing.severity = str(parsed["severity"])
        if "is_active" in parsed:
            existing.is_active = bool(parsed["is_active"])
        existing.parameters = params
        existing.version = str(parsed.get("version") or _bump_minor_version(existing.version))
        db.commit()
        db.refresh(existing)
        return ApiResponse(data=_to_rule_out(existing))

    try:
        create_payload = ValidationRuleCreate(
            rule_code=rule_code,
            name=str(parsed.get("name") or rule_code),
            description=str(parsed.get("description") or f"Custom policy rule {rule_code}"),
            version=str(parsed.get("version") or "1.0"),
            is_active=bool(parsed.get("is_active", True)),
            severity=str(parsed.get("severity") or "Medium"),
            parameters=params,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid imported rule fields: {exc}") from exc

    rule = ValidationRule(
        rule_code=create_payload.rule_code,
        name=create_payload.name,
        description=create_payload.description,
        version=create_payload.version,
        is_active=create_payload.is_active,
        severity=create_payload.severity,
        parameters=params,
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return ApiResponse(data=_to_rule_out(rule))


@router.get("/{id}/export", response_model=ApiResponse[dict])
def export_rule(
    id: int,
    format: str = Query("yaml", pattern="^(json|yaml|yml)$"),
    db: Session = Depends(get_db),
):
    rule = db.query(ValidationRule).filter(ValidationRule.id == id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="Rule not found")

    rule_out = _to_rule_out(rule)
    doc = {
        "rule_code": rule_out.rule_code,
        "name": rule_out.name,
        "description": rule_out.description,
        "version": rule_out.version,
        "severity": rule_out.severity,
        "is_active": rule_out.is_active,
        "parameters": rule_out.parameters or {},
    }
    return ApiResponse(
        data={
            "format": format,
            "content": serialize_rule_document(doc, format),
        }
    )


@router.post("/preview", response_model=ApiResponse[dict])
def preview_rule_against_case(
    payload: RulePreviewRequest,
    db: Session = Depends(get_db),
):
    case = db.query(ApplicationCase).filter(ApplicationCase.id == payload.case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail=f"Case with ID {payload.case_id} not found")

    docs = db.query(Document).filter(Document.case_id == payload.case_id).all()
    fields = db.query(ExtractedField).filter(ExtractedField.case_id == payload.case_id).all()
    claims = RuleEngine.build_claims(docs, fields)

    case_context = {
        "case_id": case.id,
        "case_number": case.case_number,
        "institution_name": case.institution_name,
        "review_date": case.review_date,
    }

    rule_code = payload.rule_code or "PREVIEW_RULE"
    if rule_code in RULE_REGISTRY:
        case_context["rule_parameters"] = {rule_code: payload.parameters}
        evaluated = RULE_REGISTRY[rule_code].evaluate(claims, case_context)
    else:
        try:
            spec = DynamicRuleDefinition.model_validate(payload.parameters)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid dynamic rule parameters: {exc}") from exc
        dyn = DynamicRule(
            rule_code=rule_code,
            name=payload.name or rule_code,
            description=payload.description or "Preview rule",
            version="preview",
            severity=payload.severity,
            spec=spec,
        )
        evaluated = dyn.evaluate(claims, case_context)

    return ApiResponse(
        data={
            "case_id": case.id,
            "case_number": case.case_number,
            "finding_count": len(evaluated),
            "findings": [f.model_dump() for f in evaluated],
        }
    )


@router.patch("/{id}", response_model=ApiResponse[ValidationRuleOut])
def update_rule(
    id: int,
    payload: ValidationRuleUpdate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    rule = db.query(ValidationRule).filter(ValidationRule.id == id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="Rule not found")

    if payload.name is not None:
        rule.name = payload.name.strip()
    if payload.description is not None:
        rule.description = payload.description.strip()
    if payload.is_active is not None:
        rule.is_active = payload.is_active
    if payload.severity is not None:
        rule.severity = payload.severity
    if payload.parameters is not None:
        if rule.rule_code not in RULE_REGISTRY:
            try:
                rule.parameters = DynamicRuleDefinition.model_validate(payload.parameters).model_dump(
                    exclude_none=True
                )
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"Invalid dynamic rule parameters: {exc}") from exc
        else:
            rule.parameters = payload.parameters
        if payload.version is None:
            rule.version = _bump_minor_version(rule.version)
    if payload.version is not None:
        rule.version = payload.version.strip()

    db.commit()
    db.refresh(rule)
    return ApiResponse(data=_to_rule_out(rule))


@router.delete("/{id}", response_model=ApiResponse[dict])
def delete_rule(
    id: int,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    rule = db.query(ValidationRule).filter(ValidationRule.id == id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="Rule not found")
    if rule.rule_code in RULE_REGISTRY:
        raise HTTPException(
            status_code=400,
            detail="Built-in rules cannot be deleted; disable the rule instead.",
        )

    code = rule.rule_code
    db.delete(rule)
    db.commit()
    return ApiResponse(data={"deleted": True, "rule_code": code})
