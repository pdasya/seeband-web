# Ionized impurity power-law transport

Core 0.4.2 offers `acPh`, `dis`, `acPhDis` and `ionized` in every SPB/DPB fit mode,
including S-only. `acPhDis` retains the mixed acoustic/alloy mechanism; its inputs
must not be relabelled as ionized impurity results. Its per-band conductivity
factors are T/(T + 300 C) and B T/(T + 300 D), with dimensionless C/D at 300 K.
Signed-mass DPB and SPB S-only retain the desktop structural model, independent
of A/B/C/D. Explicit DPB S-only holds the entered B (G for alloy disorder), C and
D, default 1, 1, 0, 0, and weighs S as the modes with resistivity do. SPB C displays
the actual core ratio in both resistivity modes, matching DPB; historical session
values and calculations are unchanged. See the [desktop display deviation](desktop-modes.md#how-to-read-the-scales).

## Approximation and conventions

The scientific owner selected isotropic 3D parabolic bands with a scalar
relaxation time tau(E) proportional to E^(3/2), measured from the band edge.
Its amplitude is temperature independent. There is no screened Coulomb
logarithm, dielectric model, impurity-ionization calculation or fitted exponent.
A successful fit therefore does not establish which scattering mechanism a
material actually has.

Write tau(E,T) proportional to T^beta E^(lambda-1/2). Acoustic phonons use
lambda=0, beta=-1; alloy disorder uses lambda=0, beta=0; the ionized
approximation uses lambda=2, beta=0. The general longitudinal temperature
factor is T^(lambda+1+beta). Scattering metadata are immutable and transport
moments receive lambda explicitly; requests never change a global exponent.

Use unnormalised Fermi integrals F_j(eta)=integral x^j/(1+exp(x-eta)) dx.
For a band with mass sign s, eta=s*(mu_K-edge_K)/T. Energies with suffix K
are energies divided by k_B. e is the positive elementary charge.

## Single-band ionized expressions

With t=T/(300 K), the free normalization A has units S/m:

- sigma=A*t^3*F_2(eta), rho=1/sigma.
- S=-s*(k_B/e)*[4 F_3/(3 F_2)-eta], in V/K.
- L=(k_B/e)^2*[5 F_4/(3 F_2)-(4 F_3/(3 F_2))^2].
- kappa_e=L*sigma*T, in W/(m K).
- R_H=-s*[3*pi^2*hbar^3/(e*(2*k_B*m_e)^(3/2))]
  _T^(-3/2)_|m|^(-3/2)*(1/2)*F_(7/2)/F_2^2, in m^3/C.

The Hall moment contains tau squared: its Fermi order is 2*lambda-1/2,
not lambda-1/2. The coefficient is (2*lambda+1/2)/(lambda+1)^2.
Mass m is in electron-mass units; the SPB convention retains the reference
single-valley mass used by the existing model.

## Double-band composition

Retain public R and N=N2/N1, with internal r=R/N. The free B is a relative
conductivity normalization, absorbing microscopic mass and scattering
prefactors; it is not an impurity-density ratio.

sigma_1=A*t^3*F_2(eta_1), sigma_2=A*t^3*(B/|r|)*F_2(eta_2).
Sum sigma=sigma_1+sigma_2, rho=1/sigma, and w_i=sigma_i/sigma.
Then S=w_1*S_1+w_2*S_2 and R_H=w_1^2*R_H1+w_2^2*R_H2.
Hall keeps the existing reference valley convention: the second-band mass
normalization is r*m1*N^(5/3), equivalent to the N^(-5/2)*|r|^(-3/2)
factor relative to band 1. Carrier statistics and root certification do not
change with the scattering choice.

The electronic thermal conductivity leaves out the bipolar term, which is
reported separately:

kappa_e=T*(L_1*sigma_1+L_2*sigma_2)
kappa_bip=T*sigma_1*sigma_2/(sigma_1+sigma_2)*(S_1-S_2)^2.

Their sum is the open-circuit electronic thermal conductivity.

The plotted Seebeck contributions are w_i*S_i, rather than each band's
standalone S_i. Carrier densities without Hall remain relative reference values.

## Explicit DPB weight (#247)

With explicit parabolic bands the same weight is NB/M, using positive
single-valley mass ratio M and valley-count ratio N. B is an editable fixed
input in S-only (default 1). With resistivity it is fitted or held. The
default bounds [1e-4, 10000] admit the conditional Coulomb benchmark B=M²
throughout the default mass range. The signed-mass legacy path retains the
acoustic weight B/|r| = BN/R. B's default fit bounds are 0.1-10 and editable,
reaching B = R^2 for |R| of about 0.3-3 and further when widened; S-only fixes
B at 1. Its
ionized results carry the caution `dpb_ionized_acoustic_weight`.

The benchmark assumes isotropic parabolic valleys, the unscreened power law
tau proportional to sqrt(m) E^(3/2), and the same impurity charge, density and
permittivity in both bands. Then sigma_i is proportional to N_i m_i, so B = M^2.
Brooks-Herring screening moves that benchmark by a factor of about 0.6-2 at
10^19 cm^-3, so B remains a fitted, empirical normalization.
`tests/test_ionized_band_weight.py` compares the core's band-2 conductivity
ratio at B = M^2 with direct SI Boltzmann integrals of the Coulomb lifetime, at
M from 0.25 to 4, N = 1 and 3/2 and two band offsets, and the acoustic weight
with the deformation-potential lifetime as a control. See the [derivation and literature](../../../apps/site/src/pages/conventions.mdx#ionized-impurities-in-explicit-dpb).

## Fitting and starting estimates

Ionized fitting uses verified-sequential-v2 with the existing absolute stage
objectives and bounds. Explicit legacy requests are rejected, without fallback.
SPB numerical estimates use the selected mechanism. DPB neural estimates are
unavailable for ionized because the supplied networks were trained under a
different transport law; users supply starts manually.

The same predictions supply curves, measured-temperature residuals and fitting.
Fermi-window moments are centered to avoid cancellation in degenerate S and L;
scaled Boltzmann tails retain ratios before exponent underflow. Tests compare
independent adaptive quadrature and physical limits, as well as band-sum,
sign, normalization and interleaved-mechanism behavior. Historical captures
remain compatibility evidence, not validation of this new approximation.
