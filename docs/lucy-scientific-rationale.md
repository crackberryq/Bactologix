# Scientific reasoning behind Bactologix settings

## Why HybAs skips Racon with Illumina-only reads

In the HybAs 10 development workflow at commit 92bf128, the Racon stage aligns Oxford Nanopore (ONT) reads to the draft assembly and uses those alignments to build a consensus. An Illumina-only sample supplies no ONT reads. HybAs therefore carries the existing assembly forward at this stage. Changing the Racon round count cannot make a Racon pass execute on this input. This restriction belongs to the HybAs workflow. Standalone Racon also supports polishing with short accurate reads when they are supplied with suitable alignments. [HybAs polishing routes](https://github.com/crackberryq/Bactomics_HybAs/blob/92bf128b99f89913a7ccb33d9d9c90df9ec80af3/README.md#polishing-routes) · [Racon documentation](https://github.com/lbcb-sci/racon#description)

## When Polypolish can use Illumina reads

Polypolish uses short-read alignments as evidence for base corrections. Considering several placements of a read helps it use information in repeated regions where a single best placement can be misleading. Its published evaluation addressed short-read polishing of long-read bacterial assemblies. HybAs also provides an Illumina-only workflow route that can invoke Polypolish. Whether it runs depends on the installed workflow, the chosen settings and the mapped reads. The existence of this route alone cannot establish how much a particular Illumina-only assembly will improve. [Wick and Holt, 2022](https://doi.org/10.1371/journal.pcbi.1009802) · [HybAs polishing routes](https://github.com/crackberryq/Bactomics_HybAs/blob/92bf128b99f89913a7ccb33d9d9c90df9ec80af3/README.md#polishing-routes)

## What one round of Racon means

For a compatible input and polishing mode, one Racon round means aligning reads to the current assembly and computing one consensus update. A subsequent round uses the updated assembly. The number of passes describes how much processing was requested. It cannot predict which pass is most accurate for an isolate. In HybAs, the stage execution record identifies which stages ran and which stage supplied the final assembly. Stage comparisons and independent evidence, when available, help evaluate changes. [Racon documentation](https://github.com/lbcb-sci/racon#description) · [HybAs stage records](https://github.com/crackberryq/Bactomics_HybAs/blob/92bf128b99f89913a7ccb33d9d9c90df9ec80af3/README.md#polishing-routes)

## Why Medaka asks about the basecaller

Medaka uses a trained model to infer consensus from Oxford Nanopore sequence data. The basecaller and its model affect the error patterns the consensus model is expected to recognize. Medaka can identify compatible models from suitable input metadata. If that information is missing, the run's recorded model choice or explicit fallback policy matters. A fallback choice should be described as a fallback, with the detected evidence reported separately. [Medaka model selection](https://github.com/nanoporetech/medaka#models) · [HybAs model selection policy](https://github.com/crackberryq/Bactomics_HybAs/blob/92bf128b99f89913a7ccb33d9d9c90df9ec80af3/docs/RELEASE_10.0.0a6.md)

## Why AWARE reviews identification before filtering

Kraken 2 uses a reference database to assign sequence evidence to taxa. The database and the reads influence which assignments are possible. In HybAs, an AWARE target decision and a platform's own support for that target can affect which reads continue to assembly. These decisions can therefore change the biological material represented in the output. Turning AWARE off in the supported workflow skips this classification and filtering route. A high assignment percentage is a proportion for the stated evidence and denominator. Interpreting sample purity requires further evidence. [Wood, Lu and Langmead, 2019](https://doi.org/10.1186/s13059-019-1891-0) · [HybAs AWARE policy](https://github.com/crackberryq/Bactomics_HybAs/blob/92bf128b99f89913a7ccb33d9d9c90df9ec80af3/README.md#aware-policy)

## Why N50 and BUSCO answer different questions

N50 summarizes assembly continuity. Sort contigs from longest to shortest and add their lengths until they cover at least half the assembly. The length of the contig at that point is N50. Joining contigs can increase N50 even if the joins are wrong. BUSCO measures recovery of marker genes expected in the chosen lineage. A high BUSCO completeness score indicates recovery of those markers and leaves local base errors and some structural errors unresolved. Interpret both alongside the reference or read evidence available for the run. [QUAST, Gurevich et al., 2013](https://doi.org/10.1093/bioinformatics/btt086) · [BUSCO, Simão et al., 2015](https://doi.org/10.1093/bioinformatics/btv351)

## Why read support after polishing is only one line of evidence

HybAs polishing validation can map Illumina reads back to the final assembly and examine evidence at changed locations. Agreement with those reads is informative. If the same reads helped polish the assembly, this check reuses evidence and cannot provide an independent accuracy measurement. Record the evaluated stage, the mapped positions and the reads used when interpreting a change. [HybAs polishing validation](https://github.com/crackberryq/Bactomics_HybAs/blob/92bf128b99f89913a7ccb33d9d9c90df9ec80af3/docs/RELEASE_10.0.0a9.md)

## Why a sequence match needs experimental interpretation

Sequence similarity can support a proposed gene function. Expression and a measurable phenotype under the conditions of interest require additional evidence. For example, a homology hit in a GeneScope report supports a candidate for investigation. Demonstrating performance in an engineering application requires measurements for that application. Separately, a missing result file or an unexecuted assessment leaves the question unanswered. Use a recorded negative result only when the relevant assessment ran and reported it. [Gene Ontology evidence guide](https://geneontology.org/docs/guide-go-evidence-codes/) · [Bactologix assessment coverage](report-evidence-integrity.md)

## Polishing strategy

HybAs reviews polishing eligibility separately for each sample's read mode. Its Racon and Medaka stages use Nanopore evidence. Polypolish uses Illumina reads. Medaka also needs a compatible model. An installed round count or an automatic setting is a starting choice. Read type alone cannot establish which choice performs best on a particular assembly. The setup adviser reports the configured route and source defaults for each input. [Setup adviser](setup-adviser.md#source-starting-settings) · [Racon](#why-hybas-skips-racon-with-illumina-only-reads) · [Polypolish](#when-polypolish-can-use-illumina-reads) · [Medaka](#why-medaka-asks-about-the-basecaller)
