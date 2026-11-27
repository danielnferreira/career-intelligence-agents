from graphql import GraphQLError
from graphql.language import (
    FieldNode,
    FragmentSpreadNode,
    InlineFragmentNode,
)
from graphql.utilities import value_from_ast_untyped
from graphql.validation import ASTValidationRule
from strawberry.extensions import SchemaExtension

PAGES = {
    "evidence",
    "jobs",
    "resumeTemplates",
    "resumeVersions",
    "workflowRuns",
    "agentRuns",
    "matchAssessments",
    "usage",
    "marketInsights",
    "applications",
}
FLAT_LISTS = {
    "opportunities": 50,
    "tailoredResumes": 20,
    "workflowRecords": 20,
    "baseCvs": 100,
    "evidenceCitations": 20,
}


class QueryBudget(SchemaExtension):
    def on_operation(self):
        variables = self.execution_context.variables or {}

        class BudgetRule(ASTValidationRule):
            def enter_operation_definition(self, node, *_):
                values = dict(variables)
                for definition in node.variable_definitions or ():
                    if definition.variable.name.value not in values and definition.default_value:
                        values[definition.variable.name.value] = value_from_ast_untyped(
                            definition.default_value
                        )
                cost = [0]

                def visit(selections, multiplier=1, root=True, seen=frozenset()):
                    for selection in selections:
                        if cost[0] > 2000:
                            return
                        if isinstance(selection, FieldNode):
                            name = selection.name.value
                            count = multiplier
                            if root and name in FLAT_LISTS:
                                count = FLAT_LISTS[name]
                                if name == "opportunities":
                                    arguments = {
                                        argument.name.value: value_from_ast_untyped(
                                            argument.value, values
                                        )
                                        for argument in selection.arguments or ()
                                    }
                                    supplied = arguments.get("filter") or {}
                                    limit = (
                                        supplied.get("limit", 50)
                                        if isinstance(supplied, dict)
                                        else 10000
                                    )
                                    count = (
                                        limit
                                        if isinstance(limit, int)
                                        and not isinstance(limit, bool)
                                        and 1 <= limit <= 100
                                        else 10000
                                    )
                            if root and name in PAGES:
                                arguments = {
                                    argument.name.value: value_from_ast_untyped(
                                        argument.value, values
                                    )
                                    for argument in selection.arguments or ()
                                }
                                first = arguments.get("first", 20)
                                count = (
                                    first
                                    if isinstance(first, int)
                                    and not isinstance(first, bool)
                                    and 1 <= first <= 100
                                    else 10000
                                )
                            weight = 20 if name in ("data", "description", "text", "excerpt") else 1
                            cost[0] += count * weight
                            if selection.selection_set:
                                visit(selection.selection_set.selections, count, False, seen)
                        elif isinstance(selection, InlineFragmentNode):
                            visit(selection.selection_set.selections, multiplier, root, seen)
                        elif isinstance(selection, FragmentSpreadNode):
                            name = selection.name.value
                            fragment = self.context.get_fragment(name)
                            if fragment and name not in seen:
                                visit(
                                    fragment.selection_set.selections,
                                    multiplier,
                                    root,
                                    seen | {name},
                                )

                visit(node.selection_set.selections)
                if cost[0] > 2000:
                    self.report_error(
                        GraphQLError(
                            "Query complexity budget exceeded; request fewer records or fields",
                            nodes=[node],
                            extensions={"code": "QUERY_COMPLEXITY"},
                        )
                    )

        self.execution_context.validation_rules += (BudgetRule,)
        yield
