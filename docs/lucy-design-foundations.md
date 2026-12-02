# How Bactologix and its AWARE workflows work together

## How Bactologix decides which software and inputs a run uses

Bactologix manages registered samples, installed pipeline versions, saved configurations and jobs. A draft binds a sample to a pipeline source and configuration. The workflow engine supplies the analysis rules. A researcher can therefore ask three different questions about the same setting. What does the installed version accept? What did this draft save? What actually ran in the completed attempt? Read the version's configuration interface, the saved draft and the execution record respectively. [Compatibility registry](../compatibility/README.md) · [Run Methods and provenance](run-methods.md)

## What HybAs AWARE decides

HybAs AWARE uses saved taxonomic evidence to help decide what to assemble. In compatible AWARE+ versions, Off skips the identification route. Taxonomy only keeps the observed assignments for review. Auto filter uses the workflow's decision policy and can pause for a decision when evidence is weak or disagrees across platforms. Split by taxonomy prepares derived sample choices while keeping ambiguous and unclassified evidence separate. A finished identification stage can produce a report before a final assembly exists. A user's request for a final assembly therefore requires checking for an actual assembly product. [AWARE outputs and mode controls](AWARE_OUTPUTS.md) · [Identification review](identification-review.md)

## What BaSIS AWARE reviews and how follow-up differs from screening

BaSIS screening, review of reported evidence, and a reviewed follow-up are distinct stages. A follow-up ties a question and its selected evidence to a saved parent screen. It preserves the identity of that screen while investigating the selected records. The selection presets affect which reported findings receive review. Assessment coverage depends on the inputs, tools and reference resources actually used. A skipped assessment leaves an open question. For a specific isolate, an answer needs its own report, recorded method and coverage. [Reviewed BaSIS follow-up](REVIEWED_FOLLOWUP.md) · [Report identity and assessment coverage](report-evidence-integrity.md)

## Why GeneScope asks for an application and a reference database

GeneScope evaluates annotated inputs against the selected application package and prepared database. MICP is one bundled application. A different application can define a different question, evidence set and report. The same isolate may consequently have several GeneScope runs whose results answer different questions. Lucy should identify the run and application before comparing them. [GeneScope setup and inputs](micpscope.md) · [Migration and compatibility](genescope-migration.md)

## Why a pipeline sequence keeps each sample and stage explicit

A pipeline sequence stores ordered stages, registered sample IDs and its pilot setting. A downstream stage needs the compatible products of its upstream stage for that sample. An existing draft shows the intended configuration. Its presence cannot establish that the upstream stage generated a usable output. Keeping the originating run ID with an output lets a researcher revisit which assembly or annotation the next stage consumed. [Bactologix application guide](../README.md) · [Output preservation](output-preservation.md)

## How Lucy builds an action plan for a comparison

A Lucy action plan is composed in chat. A Bactologix pipeline sequence is a saved biological analysis workflow. A request such as “compare the GC content of those two isolates” can be answered from saved measurements without running another biological analysis. The two inputs are resolved against the conversation and workspace. The model can choose one measurement lookup per isolate and then a comparison step. Each lookup needs a comparable final-assembly source. If several runs qualify, the researcher can choose which to use. If an observation is missing, the difference remains unknown. Subtracting one GC percentage from another gives a difference in percentage points. Gene Ontology (GO) annotation is a different question, so an ambiguous reference to “GO content” may require clarification. [Lucy command catalogue](lucy-command-catalogue.md) · [Assessment coverage](report-evidence-integrity.md)

## Which evidence explains a decision

The packaged Bactologix manual describes the application version. A selected pipeline's pinned manual describes the workflow version. A method paper describes the algorithm and the data on which it was evaluated. The recorded run describes the options and results for a particular isolate. For example, the upstream Racon manual documents short-read support, and the HybAs implementation documents why it skips its own Racon stage on an Illumina-only run. Both facts are needed to explain that decision. A developer's personal or historical motivation needs an explicit design record. Where the sources are silent, the rationale remains undocumented. [Scientific rationale and primary references](lucy-scientific-rationale.md)
