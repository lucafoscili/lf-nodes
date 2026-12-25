import ast
import math
import operator
import re

from numbers import Real

from comfy_api.latest import io

from . import CATEGORY
from ...utils.constants import Input
from ...utils.helpers.logic import normalize_input_list, normalize_list_to_value, not_none
from ...utils.node import lf_schema, tell, ui_widget

_OPERATORS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
    ast.UAdd: operator.pos, ast.USub: operator.neg,
}

# region calculate
def calculate(formula: str, values: dict[str, float | None]) -> float:
    """What ``formula`` gives for ``values``, each a variable of it and None where nothing is connected.

    A formula holds numbers, those variables, ``+ - * / // % **``, brackets, and the constants and functions of Python's
    ``math``: ``"math.sqrt(a ** 2 + b ** 2) / math.pi"``. Nothing else in it is ever run, and a formula that has no
    answer raises ValueError with the reason.
    """

    def value_of(node: ast.expr) -> float:
        match node:
            case ast.Constant(value=int() | float() as number):
                return float(number)
            case ast.Name(id=name) if name in values:
                if values[name] is None:
                    raise ValueError(f"it uses {name}, and nothing comes in there")
                return values[name]
            case ast.UnaryOp(op=op, operand=operand) if type(op) in _OPERATORS:
                return _OPERATORS[type(op)](value_of(operand))
            case ast.BinOp(op=op, left=left, right=right) if type(op) in _OPERATORS:
                return _OPERATORS[type(op)](value_of(left), value_of(right))
            case ast.Attribute(value=ast.Name(id="math"), attr=name) if isinstance(getattr(math, name, None), float):
                return getattr(math, name)
            case ast.Call(func=ast.Attribute(value=ast.Name(id="math"), attr=name), args=args, keywords=[]) if (
                    not name.startswith("_") and callable(getattr(math, name, None))):
                given = [value_of(arg) for arg in args]  # math.gcd and its like want whole numbers as such
                return getattr(math, name)(*(int(one) if float(one).is_integer() else one for one in given))
        raise ValueError(f"it knows numbers, {', '.join(values)}, + - * / // % **, brackets and what Python's math has "
                         f"(math.pi, math.sqrt(a)), and not {ast.unparse(node)}")

    try:
        result = value_of(ast.parse(formula.strip(), mode="eval").body)
        if not isinstance(result, Real):
            raise ValueError(f"it comes to {result}, which is no real number")
        return result
    except (SyntaxError, ArithmeticError, TypeError, ValueError) as error:
        raise ValueError(f"The formula {formula!r} has no answer: {error}") from error
# endregion

# region LF_MathOperation
class LF_MathOperation(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return lf_schema(
            "LF_MathOperation", "Math operation", CATEGORY,
            inputs=[
                io.String.Input("operation", default="a * b / c + d",
                                tooltip="Math operation to execute. Use variables like 'a', 'b', 'c', 'd'."),
                io.AnyType.Input("a", optional=True, tooltip="Value or list of values for 'a'."),
                io.AnyType.Input("b", optional=True, tooltip="Value or list of values for 'b'."),
                io.AnyType.Input("c", optional=True, tooltip="Value or list of values for 'c'."),
                io.AnyType.Input("d", optional=True, tooltip="Value or list of values for 'd'."),
                ui_widget(Input.LF_CODE, ""),
            ],
            outputs=[
                io.Int.Output(display_name="int_result", tooltip="Final result as integer."),
                io.Float.Output(display_name="float_result", tooltip="Final result as float."),
            ],
        )

    @classmethod
    def execute(cls, operation, a=None, b=None, c=None, d=None, **_) -> io.NodeOutput:
        operation = normalize_list_to_value(operation)

        def total(given):
            """A variable's value, for a list its sum, and the words that say so."""
            given = normalize_input_list(given)
            numbers = [int(one) if isinstance(one, bool) else one for one in given]
            if len(numbers) == 1:
                return float(numbers[0]), f"**{numbers[0]}** <{type(numbers[0]).__name__}>"
            rows = [f"    {i}. *{one}* <{type(was).__name__}>" for i, (one, was) in enumerate(zip(numbers, given), 1)]
            return sum(numbers), "\n".join([f"**{sum(numbers)}** <list>", *rows])

        totals = {name: total(given) if not_none(given) else (None, "N/A")
                  for name, given in {"a": a, "b": b, "c": c, "d": d}.items()}
        values = {name: value for name, (value, _words) in totals.items()}

        result = calculate(operation, values)

        variables = "\n".join(f"  {name}: {words}" for name, (_value, words) in totals.items())
        filled_in = re.sub(r"\b[abcd]\b", lambda name: str(values[name[0]]), operation)
        tell(cls, {"value": f"""## Result:
  **{result}**

## Variables:
{variables}

## Full operation:
  {filled_in}
        """})

        return io.NodeOutput(int(result) if isinstance(result, int) or math.isfinite(result) else 0, result)

    @classmethod
    def validate_inputs(cls, **kwargs):
        return True
# endregion

# region Mappings
NODE_CLASS_MAPPINGS = {
    "LF_MathOperation": LF_MathOperation,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LF_MathOperation": "Math operation",
}
# endregion
