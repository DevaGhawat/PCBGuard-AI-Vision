# Course assessment — requirements provided by student

Course name: AI Vision, SRH Hochschule Heidelberg. Individual project. Moodle report/demo submission plus repository and dataset links. No presentation. Grade description: 90% examination + 10% attendance; student notes say attendance can contribute if >=5 lectures. Verify precise policy with lecturer.

The slide states **Sunday, 30 November 2026, 23:59**; 30 November 2026 is Monday. Confirm Moodle's actual deadline; aim to finish 29 November.

The professor's scope clarification requires a general-purpose annotation platform. Users must be able to label their own images with their own categories. PCB detection is the integrated AI use case and the scope of the measured experiments.

Minimum required:
1. Web app for uploaded images and manual annotation.
2. At least one active AI computer-vision model **integrated into the live app**, not run as a separate script.
3. Persisted annotations and usable exported annotations.
4. Model-quality evaluation (mAP or IoU) and quantified human effort saved relative to manual labeling.
5. Explain every selected feature, model, architecture and any fine-tuning.
6. Allowed to use and cite pretrained models and libraries. **Cannot fork or wrap existing annotation applications.**

Submission artifacts:
- Report: problem/users, features/justification, architecture/model integration, model choice/fine-tuning, quality+effort evaluation incl. failure cases, limitations/references.
- GitHub repo README; one-command setup e.g. `docker compose up`; scripts to reproduce evaluation.
- Video: full upload → AI annotate → human correction → export workflow.
- An exported dataset from this tool, in standard format, together with images. Account for DeepPCB research-use-only restriction.
