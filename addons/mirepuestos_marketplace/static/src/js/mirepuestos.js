/* mirepuestos.com — Dynamic city filter by state (vanilla JS, lightweight) */
(function () {
    'use strict';

    function filterCitiesByState(stateSelect, citySelect) {
        if (!stateSelect || !citySelect) {
            return;
        }
        var selectedOption = stateSelect.options[stateSelect.selectedIndex];
        var stateKey = selectedOption ? (selectedOption.getAttribute('data-state-id') || selectedOption.value || '') : '';
        var options = citySelect.querySelectorAll('option[data-state-id], option[data-state-slug]');
        var currentVal = citySelect.value;
        var currentStillVisible = false;

        options.forEach(function (opt) {
            var optStateId = opt.getAttribute('data-state-id') || '';
            var optStateSlug = opt.getAttribute('data-state-slug') || '';
            var show = !stateKey || optStateId === stateKey || optStateSlug === stateKey;
            opt.hidden = !show;
            opt.style.display = show ? '' : 'none';
            if (show && opt.value === currentVal) {
                currentStillVisible = true;
            }
        });

        if (currentVal && !currentStillVisible) {
            citySelect.value = '';
        }
    }

    function init() {
        document.querySelectorAll('[data-mp-state-select]').forEach(function (stateSelect) {
            var targetId = stateSelect.getAttribute('data-mp-city-target');
            var citySelect = targetId ? document.getElementById(targetId) : null;
            if (!citySelect) {
                return;
            }
            filterCitiesByState(stateSelect, citySelect);
            stateSelect.addEventListener('change', function () {
                filterCitiesByState(stateSelect, citySelect);
            });
        });

        // Multi-photo preview on /registrar-tienda
        var photoInput = document.getElementById('mp_facade_photos');
        var previewBox = document.getElementById('mp_facade_preview');
        if (photoInput && previewBox) {
            photoInput.addEventListener('change', function () {
                previewBox.innerHTML = '';
                Array.from(photoInput.files || []).slice(0, 6).forEach(function (file) {
                    if (!file.type.startsWith('image/')) {
                        return;
                    }
                    var reader = new FileReader();
                    reader.onload = function (ev) {
                        var img = document.createElement('img');
                        img.src = ev.target.result;
                        img.className = 'rounded border';
                        img.style.cssText = 'width:92px;height:72px;object-fit:cover;';
                        previewBox.appendChild(img);
                    };
                    reader.readAsDataURL(file);
                });
            });
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
