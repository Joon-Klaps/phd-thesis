# Latexmk configuration for PhD thesis
# See `man latexmk` or `latexmk -showextraoptions` for details

# Use pdflatex
$pdf_mode = 1;
$pdflatex = 'pdflatex -interaction=nonstopmode -file-line-error %O %S';

$pdf_previewer = 'open -a Skim';
$pdf_update_method = 4;        # use Skim's refresh protocol directly
# Do not set $preview_continuous_mode = 1 here — it would force every latexmk
# invocation (including one-shot `make`/`make all`) into watch mode.

$success_cmd = '/Applications/Skim.app/Contents/SharedSupport/displayline 0 %D';

# Max passes — clean builds need ~4 (pdflatex, bibtex, glossary, pdflatex x2)
$max_repeat = 5;

# Glossary support — don't fail the build if makeglossaries errors
add_cus_dep('glo', 'gls', 0, 'run_makeglossaries');
add_cus_dep('acn', 'acr', 0, 'run_makeglossaries');
sub run_makeglossaries {
    return system("makeglossaries", $_[0]);
}
push @generated_exts, 'glo', 'gls', 'glg';
push @generated_exts, 'acn', 'acr', 'alg';

# Nomenclature support
add_cus_dep('nlo', 'nls', 0, 'run_makeindex');
sub run_makeindex {
    return system("makeindex $_[0].nlo -s nomencl.ist -o $_[0].nls");
}

# Clean up extra generated files
$clean_ext = 'glo gls glg acn acr alg ist nlo nls bbl run.xml';
