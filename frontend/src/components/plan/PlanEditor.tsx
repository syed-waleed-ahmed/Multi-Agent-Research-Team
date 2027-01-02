import { Plus, X } from "lucide-react";
import { useRef } from "react";
import { NO_QUESTION, QUERY_MAX, QUESTION_MAX, planErrors } from "../../lib/draft";
import type { OwnResearcher, Plan, PlanQuestion } from "../../lib/types";
import { TextField } from "../ui/Field";
import { Select } from "../ui/Select";
import { buttonClasses, checkboxClasses, checkboxLabelClasses } from "../ui/styles";

interface PlanEditorProps {
  plan: Plan;
  onChange: (plan: Plan) => void;
  /** How many questions the chosen depth works on. */
  most: number;
  /** Whether the server can search for papers. */
  papers: boolean;
  researchers: readonly OwnResearcher[];
  /** Show what is missing; not before the visitor has tried to start. */
  showErrors: boolean;
}

/** The questions of a run with their searches, to be changed before it starts. */
export function PlanEditor({ plan, onChange, most, papers, researchers, showErrors }: PlanEditorProps) {
  const addRef = useRef<HTMLButtonElement>(null);
  const { questions } = plan;
  const errors = planErrors(plan);
  const change = (index: number, part: Partial<PlanQuestion>) =>
    onChange({
      ...plan,
      questions: questions.map((question, other) => (other === index ? { ...question, ...part } : question)),
    });
  const remove = (index: number) => {
    onChange({ ...plan, questions: questions.filter((_, other) => other !== index) });
    if (index === questions.length - 1) addRef.current?.focus();
  };
  const names = researchers.map((one) => one.name.trim()).filter(Boolean);

  return (
    <div className="space-y-5">
      <ol className="space-y-5">
        {questions.map((question, index) => (
          <li key={index} className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-2 border-l-2 border-line-strong pl-4">
            <div className="min-w-0 space-y-3">
              <TextField
                label={`Question ${index + 1}`}
                value={question.text}
                onChange={(text) => change(index, { text })}
                max={QUESTION_MAX}
                rows={2}
                error={showErrors || question.text.length > QUESTION_MAX ? errors[index]?.text : null}
              />
              <TextField
                label="Web search"
                value={question.query}
                onChange={(query) => change(index, { query })}
                max={QUERY_MAX}
                error={showErrors || question.query.length > QUERY_MAX ? errors[index]?.query : null}
                placeholder="Empty: same as the question"
              />
              {names.length > 0 && (
                <label className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-sm font-semibold">
                  Researcher
                  <Select
                    value={names.includes(question.asked_by) ? question.asked_by : ""}
                    onChange={(event) => change(index, { asked_by: event.target.value })}
                    className="w-56 font-normal"
                  >
                    <option value="">Standard Researcher</option>
                    {names.map((name) => (
                      <option key={name} value={name}>
                        {name}
                      </option>
                    ))}
                  </Select>
                </label>
              )}
            </div>
            <button
              type="button"
              aria-label={`Remove question ${index + 1}`}
              disabled={questions.length === 1}
              onClick={() => remove(index)}
              className={buttonClasses("ghost", "icon", "-mt-1.5")}
            >
              <X aria-hidden="true" className="size-4" />
            </button>
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <button
          ref={addRef}
          type="button"
          disabled={questions.length >= most}
          onClick={() => onChange({ ...plan, questions: [...questions, NO_QUESTION] })}
          className={buttonClasses("secondary", "sm")}
        >
          <Plus aria-hidden="true" className="size-4" />
          {questions.length >= most ? `${most} questions are the most at this depth` : "Add a question"}
        </button>
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          {papers && (
            <label className={checkboxLabelClasses}>
              <input
                type="checkbox"
                checked={plan.papers ?? false}
                onChange={(event) => onChange({ ...plan, papers: event.target.checked })}
                className={checkboxClasses}
              />
              Search for papers too
            </label>
          )}
          <label className={checkboxLabelClasses}>
            <input
              type="checkbox"
              checked={plan.code}
              onChange={(event) => onChange({ ...plan, code: event.target.checked })}
              className={checkboxClasses}
            />
            Add a code example
          </label>
        </div>
      </div>
      {questions.length > most && (
        <p className="text-sm text-danger">
          This depth works on at most {most} questions. Remove {questions.length - most}, or choose a deeper run.
        </p>
      )}
    </div>
  );
}
